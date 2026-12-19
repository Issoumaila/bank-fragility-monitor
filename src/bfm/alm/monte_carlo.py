"""Monte Carlo VaR / ES: simulated yield-curve factors, full revaluation of every bucket."""

from pathlib import Path

import numpy as np
import pandas as pd

from bfm.alm.market_risk import SVB, VAR_DATES, bucket_flows, curve_changes, var_es
from bfm.alm.parametric import delta_normal, factor_sensitivities, pca
from bfm.alm.revalue import load_assumptions
from bfm.curves.zero import discount_factor

N_SIMS = 10_000
SEED = 2026  # fixed: same draws at every run, so results are reproducible
CHUNK = 500  # banks per block, to keep the banks x simulations matrix small


def interp_weights(grid: np.ndarray, t: np.ndarray) -> np.ndarray:
    """Linear interpolation weights of each time t on the grid (rows: t, columns: grid)."""
    weights = np.zeros((len(t), len(grid)))
    upper = np.clip(np.searchsorted(grid, t), 1, len(grid) - 1)
    lower = upper - 1
    w = (t - grid[lower]) / (grid[upper] - grid[lower])
    weights[np.arange(len(t)), lower] = 1 - w
    weights[np.arange(len(t)), upper] = w
    return weights


def simulate(loadings: np.ndarray, variances: np.ndarray, n: int, seed: int = SEED):
    """Factor draws (n x factors) and the curve changes they imply (n x maturities)."""
    factors = np.random.default_rng(seed).standard_normal((n, len(variances))) * np.sqrt(variances)
    return factors, factors @ loadings.T


def bucket_ratios_mc(curve: pd.DataFrame, dz: np.ndarray, assumptions: dict) -> np.ndarray:
    """Value after / value before for every simulated curve (rows) and bucket (columns).

    Same valuation as scenario_ratios (log-linear discount factors, df(0) = 1), vectorized:
    the interpolation weights do not depend on the scenario, so they are computed once.
    """
    t_grid = curve["maturity_years"].to_numpy()
    zeros = curve["zero_yield"].to_numpy() + dz  # n x maturities
    log_df = np.hstack([np.zeros((len(dz), 1)), -2 * t_grid * np.log1p(zeros / 2)])
    grid = np.concatenate([[0.0], t_grid])
    ratios = np.empty((len(dz), len(assumptions["buckets"])))
    for j, spec in enumerate(assumptions["buckets"].values()):
        t, flows = bucket_flows(curve, spec, assumptions["mortgage"])
        values = np.exp(log_df @ interp_weights(grid, t).T) @ flows
        ratios[:, j] = values / (flows @ discount_factor(curve, t))
    return ratios


def tail_by_bank(amounts: np.ndarray, pnl_per_unit: np.ndarray) -> np.ndarray:
    """VaR and ES per bank (rows of amounts), from value changes per unit of each bucket."""
    out = np.empty((len(amounts), 2))
    for start in range(0, len(amounts), CHUNK):
        losses = -(amounts[start : start + CHUNK] @ pnl_per_unit.T)
        out[start : start + CHUNK] = [var_es(row) for row in losses]
    return out


def main() -> None:
    assumptions = load_assumptions()
    buckets = list(assumptions["buckets"])
    panel = pd.read_parquet(
        "data/panel/bank_quarter.parquet", columns=["idrssd", "report_date", *buckets]
    )
    zero = pd.read_parquet("data/curves/zero_curves.parquet")
    results = []
    for date in VAR_DATES:
        changes = np.array([dz for _, dz in curve_changes(zero, date)])
        loadings, variances, _ = pca(changes)
        curve = zero[zero["report_date"] == date]
        factors, dz = simulate(loadings, variances, N_SIMS)
        sens = factor_sensitivities(curve, loadings, assumptions)  # buckets x factors
        full = bucket_ratios_mc(curve, dz, assumptions) - 1  # simulations x buckets
        linear = factors @ sens.T  # same draws, first-order approximation
        banks = panel[panel["report_date"] == date].set_index("idrssd")[buckets]
        banks = banks[banks.notna().any(axis=1)]
        amounts = banks.fillna(0).to_numpy()
        tails = tail_by_bank(amounts, full)
        out = pd.DataFrame(tails, index=banks.index, columns=["var99", "es975"])
        out["securities"] = amounts.sum(axis=1)
        out["report_date"] = date
        results.append(out.reset_index())

        system = amounts.sum(axis=0, keepdims=True)
        total = system.sum()
        rows = {
            "parametric (formula)": delta_normal(system @ sens, variances),
            "Monte Carlo, linear": tail_by_bank(system, linear)[0],
            "Monte Carlo, full revaluation": tail_by_bank(system, full)[0],
        }
        print(f"\n{date:%Y-%m-%d}: {N_SIMS:,} simulations, seed {SEED}")
        for name, (var, es) in rows.items():
            var, es = float(np.ravel(var)[0]), float(np.ravel(es)[0])
            print(
                f"  {name:30s} VaR 99% {var / 1e6:6.1f} bn ({100 * var / total:.1f}%)"
                f"  ES 97.5% {es / 1e6:6.1f} bn"
            )
        if SVB in out.index:
            svb = out.loc[SVB]
            print(
                f"  SVB (full revaluation): VaR {svb['var99'] / 1e6:.1f} bn, ES {svb['es975'] / 1e6:.1f} bn"
            )
    pd.concat(results).to_parquet(Path("data/alm/monte_carlo_var.parquet"), index=False)


if __name__ == "__main__":
    main()
