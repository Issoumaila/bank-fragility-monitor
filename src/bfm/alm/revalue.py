"""Value change of each bank's securities under parallel rate shocks (RC-B Memo 2 buckets)."""

from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from bfm.curves.zero import discount_factor

ASSUMPTIONS = Path(__file__).with_name("assumptions.yaml")


def load_assumptions(path: Path = ASSUMPTIONS) -> dict:
    return yaml.safe_load(path.read_text())


def shocked_df(curve: pd.DataFrame, t: np.ndarray, shock: float) -> np.ndarray:
    """Discount factors after a parallel shift of continuously compounded zero rates."""
    return discount_factor(curve, t) * np.exp(-shock * t)


def bullet_ratio(curve: pd.DataFrame, maturity: float, shock: float) -> float:
    """Price after the shock of a bond priced at par before it (coupon = current par yield)."""
    if maturity < 0.5:  # bills: a single payment
        t = np.array([maturity])
        return float(shocked_df(curve, t, shock)[0] / discount_factor(curve, t)[0])
    t = np.arange(maturity, 0, -0.5)[::-1]
    df = discount_factor(curve, t)
    coupon = 2 * (1 - df[-1]) / df.sum()  # semiannual par coupon on the current curve
    flows = np.full(len(t), coupon / 2)
    flows[-1] += 1
    return float(flows @ shocked_df(curve, t, shock))


def mortgage_flows(maturity: float, rate: float, cpr: float) -> tuple[np.ndarray, np.ndarray]:
    """Monthly cash flows of a level-pay pool with constant prepayment, per unit of balance."""
    n = max(round(maturity * 12), 1)
    r = rate / 12
    smm = 1 - (1 - cpr) ** (1 / 12)  # single monthly mortality
    balance, flows = 1.0, np.empty(n)
    for k in range(n):
        left = n - k
        payment = balance * r / (1 - (1 + r) ** -left) if r > 0 else balance / left
        scheduled = payment - balance * r
        prepaid = smm * (balance - scheduled)
        flows[k] = payment + prepaid
        balance -= scheduled + prepaid
    return np.arange(1, n + 1) / 12, flows


def mortgage_ratio(curve: pd.DataFrame, maturity: float, shock: float, mortgage: dict) -> float:
    """Value after the shock over value before, for a pool at today's mortgage rate."""
    par_10y = curve.loc[curve["maturity_years"] == 10.0, "par_yield"].iloc[0]
    t, flows = mortgage_flows(maturity, par_10y + mortgage["rate_spread"], mortgage["cpr"])
    return float(flows @ shocked_df(curve, t, shock) / (flows @ discount_factor(curve, t)))


def bucket_ratios(curve: pd.DataFrame, shock: float, assumptions: dict) -> dict[str, float]:
    """Value after / value before, for each bucket, on one curve and one shock."""
    ratios = {}
    for name, spec in assumptions["buckets"].items():
        if spec["kind"] == "bullet":
            ratios[name] = bullet_ratio(curve, spec["maturity"], shock)
        else:
            ratios[name] = mortgage_ratio(curve, spec["maturity"], shock, assumptions["mortgage"])
    return ratios


def revalue(panel: pd.DataFrame, zero: pd.DataFrame, assumptions: dict) -> pd.DataFrame:
    """Value change of each bank's securities under each shock, in thousands of USD."""
    buckets = list(assumptions["buckets"])
    rows = []
    for report_date, banks in panel.groupby("report_date"):
        curve = zero[zero["report_date"] == report_date]
        amounts = banks[buckets]
        for shock_bp in assumptions["shocks_bp"]:
            ratios = pd.Series(bucket_ratios(curve, shock_bp / 1e4, assumptions))
            out = banks[["idrssd", "report_date"]].copy()
            out["shock_bp"] = shock_bp
            # min_count=1: a bank with no bucket reported at all gets NaN, not a zero loss.
            out["securities"] = amounts.sum(axis=1, min_count=1)
            out["value_change"] = (amounts * (ratios[buckets] - 1)).sum(axis=1, min_count=1)
            rows.append(out)
    return pd.concat(rows, ignore_index=True)


def main() -> None:
    assumptions = load_assumptions()
    columns = ["idrssd", "report_date", *assumptions["buckets"]]
    panel = pd.read_parquet("data/panel/bank_quarter.parquet", columns=columns)
    zero = pd.read_parquet("data/curves/zero_curves.parquet")
    result = revalue(panel, zero, assumptions)
    out = Path("data/alm/rate_shock.parquet")
    out.parent.mkdir(parents=True, exist_ok=True)
    result.to_parquet(out, index=False)
    print(f"{len(result):,} bank-quarter-shock rows -> {out}")
    system = result.groupby(["report_date", "shock_bp"])[["securities", "value_change"]].sum()
    system["change_pct"] = 100 * system["value_change"] / system["securities"]
    dates = pd.to_datetime(["2019-12-31", "2021-12-31", "2022-12-31"])
    print(system.loc[dates].round(1).to_string())


if __name__ == "__main__":
    main()
