"""Backtest of the rate model on 2022: predicted vs reported change in unrealized gains."""

from pathlib import Path

import numpy as np
import pandas as pd

from bfm.alm.revalue import load_assumptions
from bfm.curves.zero import discount_factor

START, END = pd.Timestamp("2021-12-31"), pd.Timestamp("2022-12-31")
HORIZON = 1.0  # years between the two dates: securities age, short ones mature
SVB = 802866


def pool_schedule(maturity: float, rate: float, cpr: float):
    """Times, cash flows and balance after each month, per unit of balance (as mortgage_flows)."""
    n = max(round(maturity * 12), 1)
    r = rate / 12
    smm = 1 - (1 - cpr) ** (1 / 12)
    balance, flows, balances = 1.0, np.empty(n), np.empty(n)
    for k in range(n):
        left = n - k
        payment = balance * r / (1 - (1 + r) ** -left) if r > 0 else balance / left
        scheduled = payment - balance * r
        prepaid = smm * (balance - scheduled)
        flows[k] = payment + prepaid
        balance -= scheduled + prepaid
        balances[k] = balance
    return np.arange(1, n + 1) / 12, flows, balances


def unrealized_change(start: pd.DataFrame, end: pd.DataFrame, spec: dict, mortgage: dict):
    """Change in unrealized gain, per unit of balance, of a security bought at the start.

    Unrealized gain = value on the curve of the date - amortized cost (the remaining balance,
    bought at par). At the end, only flows after HORIZON remain, discounted from that date.
    """
    maturity = spec["maturity"]
    if maturity <= HORIZON:
        return 0.0  # matured during the year: no unrealized gain left
    if spec["kind"] == "bullet":
        t = np.arange(maturity, 0, -0.5)[::-1]
        df = discount_factor(start, t)
        coupon = 2 * (1 - df[-1]) / df.sum()  # par on the start curve: start gain = 0
        flows = np.full(len(t), coupon / 2)
        flows[-1] += 1
        gain_start, cost_end = 0.0, 1.0
    else:
        par_10y = start.loc[start["maturity_years"] == 10.0, "par_yield"].iloc[0]
        t, flows, balances = pool_schedule(
            maturity, par_10y + mortgage["rate_spread"], mortgage["cpr"]
        )
        gain_start = float(flows @ discount_factor(start, t)) - 1.0
        cost_end = balances[round(HORIZON * 12) - 1]
    keep = t > HORIZON
    value_end = float(flows[keep] @ discount_factor(end, t[keep] - HORIZON))
    return (value_end - cost_end) - gain_start


def compare(panel: pd.DataFrame, zero: pd.DataFrame, assumptions: dict) -> pd.DataFrame:
    """Per bank: model change in unrealized gains vs reported change, START to END."""
    curve_start = zero[zero["report_date"] == START]
    curve_end = zero[zero["report_date"] == END]
    buckets = assumptions["buckets"]
    deltas = pd.Series(
        {
            name: unrealized_change(curve_start, curve_end, spec, assumptions["mortgage"])
            for name, spec in buckets.items()
        }
    )
    gain = panel["afs_fair_value"] - panel["afs_amortized_cost"]
    gain = gain + panel["htm_fair_value"] - panel["htm_amortized_cost"]
    panel = panel.assign(gain=gain)
    s = panel[panel["report_date"] == START].set_index("idrssd")
    e = panel[panel["report_date"] == END].set_index("idrssd")
    banks = s.index.intersection(e.index)  # banks filing at both dates
    s, e = s.loc[banks], e.loc[banks]
    amounts = s[list(buckets)]
    return pd.DataFrame(
        {
            "securities_start": amounts.sum(axis=1, min_count=1),
            "model_change": (amounts * deltas[list(buckets)]).sum(axis=1, min_count=1),
            "reported_change": e["gain"] - s["gain"],
        }
    )


def main() -> None:
    assumptions = load_assumptions()
    columns = [
        "idrssd",
        "report_date",
        "afs_fair_value",
        "afs_amortized_cost",
        "htm_fair_value",
        "htm_amortized_cost",
        *assumptions["buckets"],
    ]
    panel = pd.read_parquet("data/panel/bank_quarter.parquet", columns=columns)
    panel = panel[panel["report_date"].isin([START, END])]
    zero = pd.read_parquet("data/curves/zero_curves.parquet")
    result = compare(panel, zero, assumptions).dropna()
    out = Path("data/alm/backtest_2022.parquet")
    result.to_parquet(out)
    total = result.sum() / 1e6  # thousands of USD -> billions
    print(f"{len(result):,} banks filing at {START:%Y-%m-%d} and {END:%Y-%m-%d}")
    print(f"Securities at start:      {total['securities_start']:8.1f} bn USD")
    print(f"Model change in gains:    {total['model_change']:8.1f} bn USD")
    print(f"Reported change in gains: {total['reported_change']:8.1f} bn USD")
    print(f"Model / reported:         {total['model_change'] / total['reported_change']:8.2f}")
    pct = result[result["securities_start"] > 0].copy()
    pct = pct[["model_change", "reported_change"]].div(pct["securities_start"], axis=0)
    print(
        f"Rank correlation across banks (per unit of securities): {pct.corr('spearman').iloc[0, 1]:.2f}"
    )
    if SVB in result.index:
        svb = result.loc[SVB] / 1e6
        print(f"SVB: model {svb['model_change']:.1f} bn, reported {svb['reported_change']:.1f} bn")


if __name__ == "__main__":
    main()
