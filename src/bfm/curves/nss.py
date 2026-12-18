"""Nelson-Siegel-Svensson fit of the Treasury par curve at each Call Report date."""

from pathlib import Path

import numpy as np
import pandas as pd

# Grids for the two decay parameters (years). For each pair the betas are linear, so they come
# from ordinary least squares; the pair with the smallest error wins ("profile" least squares).
TAU1_GRID = np.geomspace(0.1, 10, 40)
TAU2_GRID = np.geomspace(0.5, 30, 40)
MIN_TAU_RATIO = 1.5  # tau2 >= 1.5 x tau1: two humps at the same place are not identified

# The 20-year bond was reissued in May 2020 and has traded above the smooth curve since
# (median +16 bp, above both its 10- and 30-year neighbours at 17 of 26 quarter-ends); from
# then on it is left out of the fit and kept as a diagnostic (gap_20y_bp). Before 2020 it is
# the only point between 10 and 30 years: without it the fitted curve sags there (-181 bp).
EXCLUDE_20Y_FROM = pd.Timestamp("2020-06-30")
PARAMS = ("beta0", "beta1", "beta2", "beta3", "tau1", "tau2")


def loadings(t: np.ndarray, tau1: float, tau2: float) -> np.ndarray:
    """NSS factor loadings for maturities t > 0 (years): level, slope, two curvatures."""
    x1, x2 = t / tau1, t / tau2
    slope = (1 - np.exp(-x1)) / x1
    curve1 = slope - np.exp(-x1)
    curve2 = (1 - np.exp(-x2)) / x2 - np.exp(-x2)
    return np.column_stack([np.ones_like(t), slope, curve1, curve2])


def nss_yield(t, beta0, beta1, beta2, beta3, tau1, tau2) -> np.ndarray:
    """Yield at maturities t > 0 (years) for given NSS parameters."""
    t = np.asarray(t, dtype=float)
    return loadings(t, tau1, tau2) @ np.array([beta0, beta1, beta2, beta3])


def fit_nss(t: np.ndarray, y: np.ndarray) -> dict:
    """Fit NSS to observed yields y at maturities t; return parameters and fit errors."""
    t, y = np.asarray(t, dtype=float), np.asarray(y, dtype=float)
    best = None
    for tau1 in TAU1_GRID:
        for tau2 in TAU2_GRID[TAU2_GRID >= MIN_TAU_RATIO * tau1]:
            x = loadings(t, tau1, tau2)
            betas, *_ = np.linalg.lstsq(x, y, rcond=None)
            sse = float(np.sum((x @ betas - y) ** 2))
            if best is None or sse < best[0]:
                best = (sse, betas, tau1, tau2)
    sse, betas, tau1, tau2 = best
    errors = nss_yield(t, *betas, tau1, tau2) - y
    return {
        "beta0": float(betas[0]),
        "beta1": float(betas[1]),
        "beta2": float(betas[2]),
        "beta3": float(betas[3]),
        "tau1": float(tau1),
        "tau2": float(tau2),
        "rmse_bp": float(np.sqrt(np.mean(errors**2)) * 1e4),
        "max_abs_error_bp": float(np.max(np.abs(errors)) * 1e4),
        "n_tenors": len(t),
    }


def main() -> None:
    curves = pd.read_parquet("data/curves/treasury_par.parquet")
    rows = []
    for (report_date, curve_date), curve in curves.groupby(["report_date", "curve_date"]):
        used = curve
        if report_date >= EXCLUDE_20Y_FROM:
            used = curve[curve["series"] != "DGS20"]
        fit = fit_nss(used["tenor_years"].to_numpy(), used["par_yield"].to_numpy())
        twenty = curve.loc[curve["series"] == "DGS20", "par_yield"]
        fitted_20 = nss_yield([20.0], *[fit[k] for k in PARAMS])[0]
        gap_20 = (twenty.iloc[0] - fitted_20) * 1e4 if len(twenty) else float("nan")
        rows.append(
            {"report_date": report_date, "curve_date": curve_date, **fit, "gap_20y_bp": gap_20}
        )
    params = pd.DataFrame(rows)
    out = Path("data/curves/nss_params.parquet")
    params.to_parquet(out, index=False)
    print(f"{len(params)} curves fitted -> {out}")
    print(params["rmse_bp"].describe().round(2).to_string())
    cols = ["report_date", "rmse_bp", "max_abs_error_bp", "gap_20y_bp"]
    worst = params.nlargest(5, "rmse_bp")[cols]
    print("Worst fits:")
    print(worst.round({c: 2 for c in cols[1:]}).to_string(index=False))


if __name__ == "__main__":
    main()
