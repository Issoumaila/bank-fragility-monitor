"""Parametric (delta-normal) VaR / ES on the three main factors of the yield curve."""

from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

from bfm.alm.market_risk import ES_LEVEL, SVB, VAR_DATES, VAR_LEVEL, curve_changes, scenario_ratios
from bfm.alm.revalue import load_assumptions

N_FACTORS = 3
STEP = 1e-4  # size of the factor bump used to measure sensitivities
Z_VAR = NormalDist().inv_cdf(VAR_LEVEL)  # 2.326
ES_MULT = NormalDist().pdf(NormalDist().inv_cdf(ES_LEVEL)) / (1 - ES_LEVEL)  # 2.338


def pca(changes: np.ndarray, n_factors: int = N_FACTORS):
    """Principal components of curve changes (scenarios x maturities).

    Returns loadings (maturities x factors), factor variances and the share of total variance
    each factor explains. The sign of a component is arbitrary: each factor is signed so that
    its loadings sum to a positive number.
    """
    cov = np.cov(changes, rowvar=False)
    variances, vectors = np.linalg.eigh(cov)  # ascending order
    order = np.argsort(variances)[::-1][:n_factors]
    loadings, top = vectors[:, order], variances[order]
    loadings = loadings * np.sign(loadings.sum(axis=0))
    return loadings, top, top / variances.sum()


def factor_sensitivities(curve: pd.DataFrame, loadings: np.ndarray, assumptions: dict):
    """Change in value per unit of each factor, for one unit of each bucket (buckets x factors)."""
    sens = np.empty((len(assumptions["buckets"]), loadings.shape[1]))
    for k in range(loadings.shape[1]):
        shift = STEP * loadings[:, k]
        up = scenario_ratios(curve, [(None, shift)], assumptions)[0]
        down = scenario_ratios(curve, [(None, -shift)], assumptions)[0]
        sens[:, k] = (up - down) / (2 * STEP)
    return sens


def delta_normal(exposures: np.ndarray, variances: np.ndarray):
    """VaR and ES of a loss that is linear in normal, independent factors (mean zero)."""
    sigma = np.sqrt((exposures**2) @ variances)
    return Z_VAR * sigma, ES_MULT * sigma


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
        loadings, variances, share = pca(changes)
        curve = zero[zero["report_date"] == date]
        sens = factor_sensitivities(curve, loadings, assumptions)
        banks = panel[panel["report_date"] == date].set_index("idrssd")[buckets]
        banks = banks[banks.notna().any(axis=1)]
        exposures = banks.fillna(0).to_numpy() @ sens  # banks x factors
        var, es = delta_normal(exposures, variances)
        out = pd.DataFrame({"var99": var, "es975": es}, index=banks.index)
        out["securities"] = banks.sum(axis=1)
        out["report_date"] = date
        results.append(out.reset_index())
        svar, ses = delta_normal(exposures.sum(axis=0, keepdims=True), variances)
        total = out["securities"].sum()
        maturities = curve["maturity_years"].to_numpy()
        print(f"\n{date:%Y-%m-%d}: {len(changes)} quarterly changes")
        print("  Variance explained by factor: " + ", ".join(f"{s:.1%}" for s in share))
        picks = [list(maturities).index(m) for m in (0.5, 2.0, 5.0, 10.0, 30.0)]
        print("  Loadings at 0.5 / 2 / 5 / 10 / 30 years:")
        for k in range(N_FACTORS):
            print(f"    factor {k + 1}: " + " ".join(f"{loadings[i, k]:+.2f}" for i in picks))
        print(f"  System VaR 99%:  {svar[0] / 1e6:7.1f} bn USD ({100 * svar[0] / total:.1f}%)")
        print(f"  System ES 97.5%: {ses[0] / 1e6:7.1f} bn USD ({100 * ses[0] / total:.1f}%)")
        if SVB in out.index:
            print(
                f"  SVB: VaR {out.loc[SVB, 'var99'] / 1e6:.1f} bn, ES {out.loc[SVB, 'es975'] / 1e6:.1f} bn"
            )
    out_path = Path("data/alm/parametric_var.parquet")
    pd.concat(results).to_parquet(out_path, index=False)


if __name__ == "__main__":
    main()
