"""Market risk on securities: DV01, effective duration and historical VaR / ES per bank."""

from pathlib import Path

import numpy as np
import pandas as pd

from bfm.alm.revalue import load_assumptions, mortgage_flows, revalue
from bfm.curves.zero import discount_factor

VAR_DATES = pd.to_datetime(["2021-12-31", "2026-09-30"])
VAR_LEVEL, ES_LEVEL = 0.99, 0.975
SVB = 802866


def sensitivities(panel: pd.DataFrame, zero: pd.DataFrame, assumptions: dict) -> pd.DataFrame:
    """DV01 (thousands of USD lost per +1 bp) and effective duration, per bank-quarter."""
    rows = revalue(panel, zero, {**assumptions, "shocks_bp": [-1, 1]})
    key = ["idrssd", "report_date"]
    down = rows[rows["shock_bp"] == -1].set_index(key)
    up = rows[rows["shock_bp"] == 1].set_index(key)
    out = down[["securities"]].copy()
    out["dv01"] = (down["value_change"] - up["value_change"]) / 2
    out["duration"] = out["dv01"] / out["securities"].where(out["securities"] > 0) / 1e-4
    return out.reset_index()


def var_es(losses: np.ndarray, var_level: float = VAR_LEVEL, es_level: float = ES_LEVEL):
    """Historical VaR and expected shortfall of a sample of losses (positive = loss)."""
    var = np.quantile(losses, var_level, method="inverted_cdf")
    tail = losses[losses >= np.quantile(losses, es_level, method="inverted_cdf")]
    return float(var), float(tail.mean())


def curve_changes(zero: pd.DataFrame, until: pd.Timestamp) -> list[tuple[pd.Timestamp, np.ndarray]]:
    """Quarterly changes in zero yields, each ending on or before `until` (no look-ahead)."""
    wide = zero.pivot(index="report_date", columns="maturity_years", values="zero_yield")
    wide = wide[wide.index <= until].sort_index()
    diffs = wide.diff().dropna()
    return [(date, row.to_numpy()) for date, row in diffs.iterrows()]


def shifted_curve(curve: pd.DataFrame, dz: np.ndarray) -> pd.DataFrame:
    """Today's zero curve plus a historical change, absolute, maturity by maturity."""
    t = curve["maturity_years"].to_numpy()
    z = curve["zero_yield"].to_numpy() + dz
    return pd.DataFrame({"maturity_years": t, "discount_factor": (1 + z / 2) ** (-2 * t)})


def bucket_flows(curve: pd.DataFrame, spec: dict, mortgage: dict):
    """Cash flows of the bucket's representative security, set on today's curve."""
    maturity = spec["maturity"]
    if spec["kind"] == "mortgage":
        par_10y = curve.loc[curve["maturity_years"] == 10.0, "par_yield"].iloc[0]
        return mortgage_flows(maturity, par_10y + mortgage["rate_spread"], mortgage["cpr"])
    if maturity < 0.5:
        return np.array([maturity]), np.array([1.0])
    t = np.arange(maturity, 0, -0.5)[::-1]
    df = discount_factor(curve, t)
    flows = np.full(len(t), (1 - df[-1]) / df.sum())  # semiannual par coupon / 2
    flows[-1] += 1
    return t, flows


def scenario_ratios(curve: pd.DataFrame, scenarios: list, assumptions: dict) -> np.ndarray:
    """Value after / value before, scenarios in rows, buckets in columns."""
    ratios = np.empty((len(scenarios), len(assumptions["buckets"])))
    for j, spec in enumerate(assumptions["buckets"].values()):
        t, flows = bucket_flows(curve, spec, assumptions["mortgage"])
        base = flows @ discount_factor(curve, t)
        for i, (_, dz) in enumerate(scenarios):
            ratios[i, j] = flows @ discount_factor(shifted_curve(curve, dz), t) / base
    return ratios


def historical_var(panel: pd.DataFrame, zero: pd.DataFrame, date, assumptions: dict):
    """Per bank at `date`: VaR and ES of the quarterly loss over past curve changes."""
    buckets = list(assumptions["buckets"])
    curve = zero[zero["report_date"] == date]
    scenarios = curve_changes(zero, date)
    ratios = scenario_ratios(curve, scenarios, assumptions)
    banks = panel[panel["report_date"] == date].set_index("idrssd")[buckets]
    banks = banks[banks.notna().any(axis=1)]  # no bucket at all: unknown, left out
    losses = -(banks.fillna(0).to_numpy() @ (ratios - 1).T)  # banks x scenarios
    stats = [var_es(row) for row in losses]
    out = pd.DataFrame(stats, index=banks.index, columns=["var99", "es975"])
    out["securities"] = banks.sum(axis=1)
    out["report_date"] = date
    out["n_scenarios"] = len(scenarios)
    system = losses.sum(axis=0)
    worst = scenarios[int(system.argmax())][0]
    return out.reset_index(), var_es(system), worst


def main() -> None:
    assumptions = load_assumptions()
    columns = ["idrssd", "report_date", *assumptions["buckets"]]
    panel = pd.read_parquet("data/panel/bank_quarter.parquet", columns=columns)
    zero = pd.read_parquet("data/curves/zero_curves.parquet")
    out_dir = Path("data/alm")
    out_dir.mkdir(parents=True, exist_ok=True)

    sens = sensitivities(panel, zero, assumptions)
    sens.to_parquet(out_dir / "sensitivities.parquet", index=False)
    system = sens.groupby("report_date")[["securities", "dv01"]].sum()
    system["duration"] = system["dv01"] / system["securities"] / 1e-4
    print("System DV01 (USD million per bp) and duration:")
    print((system.loc[VAR_DATES].assign(dv01=system["dv01"] / 1e3)).round(2).to_string())

    results = []
    for date in VAR_DATES:
        banks, (svar, ses), worst = historical_var(panel, zero, date, assumptions)
        results.append(banks)
        total = banks["securities"].sum()
        print(f"\n{date:%Y-%m-%d}: {banks['n_scenarios'].iloc[0]} quarterly scenarios")
        print(f"  System VaR 99%: {svar / 1e6:7.1f} bn USD ({100 * svar / total:.1f}%)")
        print(f"  System ES 97.5%: {ses / 1e6:7.1f} bn USD ({100 * ses / total:.1f}%)")
        print(f"  Worst scenario for the system: quarter ending {worst:%Y-%m-%d}")
        svb = banks[banks["idrssd"] == SVB]
        if len(svb):
            s = svb.iloc[0]
            print(f"  SVB: VaR {s['var99'] / 1e6:.1f} bn, ES {s['es975'] / 1e6:.1f} bn")
    pd.concat(results).to_parquet(out_dir / "historical_var.parquet", index=False)


if __name__ == "__main__":
    main()
