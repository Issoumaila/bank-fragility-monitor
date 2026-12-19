"""Backtest of the three VaR methods: does next quarter's loss exceed today's VaR 99%?"""

import math
from pathlib import Path

import numpy as np
import pandas as pd

from bfm.alm.market_risk import VAR_LEVEL, var_es
from bfm.alm.monte_carlo import bucket_ratios_mc, simulate
from bfm.alm.parametric import delta_normal, factor_sensitivities, pca
from bfm.alm.revalue import load_assumptions

FIRST = pd.Timestamp("2006-03-31")  # 20 quarterly changes of history behind the first VaR
N_SIMS = 10_000


def kupiec(n: int, x: int, p: float = 1 - VAR_LEVEL) -> tuple[float, float]:
    """Kupiec proportion-of-failures test: likelihood ratio and p-value (chi-square, 1 df)."""

    def loglik(q: float) -> float:
        a = (n - x) * math.log(1 - q) if n > x else 0.0
        b = x * math.log(q) if x > 0 else 0.0
        return a + b

    lr = max(-2 * (loglik(p) - loglik(x / n)), 0.0)
    return lr, math.erfc(math.sqrt(lr / 2))  # P(chi2 with 1 df > lr)


def var_three_ways(curve, history: np.ndarray, amounts: np.ndarray, assumptions: dict) -> dict:
    """System VaR 99% at one date: historical, parametric and Monte Carlo (full revaluation)."""
    hist_pnl = (bucket_ratios_mc(curve, history, assumptions) - 1) @ amounts
    loadings, variances, _ = pca(history)
    param, _ = delta_normal(amounts @ factor_sensitivities(curve, loadings, assumptions), variances)
    _, dz = simulate(loadings, variances, N_SIMS)
    mc_pnl = (bucket_ratios_mc(curve, dz, assumptions) - 1) @ amounts
    return {
        "historical": var_es(-hist_pnl)[0],
        "parametric": float(param),
        "monte_carlo": var_es(-mc_pnl)[0],
    }


def backtest(zero: pd.DataFrame, amounts: pd.DataFrame, assumptions: dict) -> pd.DataFrame:
    """For each quarter from FIRST: VaR on that date, and the loss over the next quarter.

    The realized loss applies the actual next-quarter curve change to the portfolio held at
    the date (static portfolio, as the VaR assumes). History stops at the date: no look-ahead.
    """
    wide = zero.pivot(index="report_date", columns="maturity_years", values="zero_yield")
    changes = wide.diff()
    dates = wide.index
    rows = []
    for i, date in enumerate(dates[:-1]):
        if date < FIRST:
            continue
        curve = zero[zero["report_date"] == date]
        history = changes.loc[dates[1] : date].to_numpy()
        held = amounts.loc[date].to_numpy()
        var = var_three_ways(curve, history, held, assumptions)
        next_change = changes.loc[dates[i + 1]].to_numpy()[None, :]
        realized = -float(((bucket_ratios_mc(curve, next_change, assumptions) - 1) @ held)[0])
        rows.append({"report_date": date, "realized_loss": realized, **var})
    return pd.DataFrame(rows)


def main() -> None:
    assumptions = load_assumptions()
    buckets = list(assumptions["buckets"])
    panel = pd.read_parquet("data/panel/bank_quarter.parquet", columns=["report_date", *buckets])
    amounts = panel.groupby("report_date")[buckets].sum()  # system portfolio per quarter
    zero = pd.read_parquet("data/curves/zero_curves.parquet")
    result = backtest(zero, amounts, assumptions)
    result.to_parquet(Path("data/alm/var_backtest.parquet"), index=False)
    n = len(result)
    print(
        f"{n} quarters, {result['report_date'].min():%Y-%m-%d} to "
        f"{result['report_date'].max():%Y-%m-%d}; expected exceedances at 99%: {n * 0.01:.1f}"
    )
    for method in ("historical", "parametric", "monte_carlo"):
        hit = result["realized_loss"] > result[method]
        _, pvalue = kupiec(n, int(hit.sum()))
        when = ", ".join(f"{d:%Y-%m-%d}" for d in result.loc[hit, "report_date"])
        print(f"  {method:12s} exceedances {int(hit.sum())}  Kupiec p-value {pvalue:.3f}  [{when}]")
    late = result[(result["report_date"] >= "2021-09-30") & (result["report_date"] <= "2022-12-31")]
    print("\nQuarter starting on (bn USD): realized loss next quarter vs VaR 99%")
    print((late.set_index("report_date") / 1e6).round(1).to_string())


if __name__ == "__main__":
    main()
