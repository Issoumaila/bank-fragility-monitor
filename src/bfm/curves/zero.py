"""Zero-coupon curve bootstrapped from the fitted NSS par curve, at each Call Report date."""

from pathlib import Path

import numpy as np
import pandas as pd

from bfm.curves.nss import PARAMS, nss_yield

STEP = 0.5  # Treasury notes and bonds pay semiannual coupons
MAX_MATURITY = 30.0


def bootstrap(params: dict | pd.Series) -> pd.DataFrame:
    """Discount factors and zero yields every 6 months, from par yields on the NSS curve.

    A par bond is worth 1: c/2 x (df_1 + ... + df_n) + df_n = 1, with c the par yield at
    maturity n. Knowing df_1 ... df_{n-1}, solve for df_n, then move 6 months on.
    """
    maturities = np.arange(STEP, MAX_MATURITY + STEP / 2, STEP)
    par = nss_yield(maturities, *[params[k] for k in PARAMS])
    dfs = np.empty(len(maturities))
    for i, coupon in enumerate(par / 2):
        dfs[i] = (1 - coupon * dfs[:i].sum()) / (1 + coupon)
    zero = 2 * (dfs ** (-1 / (2 * maturities)) - 1)  # semiannual compounding, as CMT yields
    return pd.DataFrame(
        {"maturity_years": maturities, "par_yield": par, "discount_factor": dfs, "zero_yield": zero}
    )


def discount_factor(curve: pd.DataFrame, t) -> np.ndarray:
    """Discount factor at any maturity t (years), log-linear between grid points.

    Below 6 months, interpolates between df(0) = 1 and df(0.5): a flat forward rate.
    """
    grid = np.concatenate([[0.0], curve["maturity_years"].to_numpy()])
    log_df = np.concatenate([[0.0], np.log(curve["discount_factor"].to_numpy())])
    t = np.asarray(t, dtype=float)
    if (t < 0).any() or (t > grid[-1]).any():
        raise ValueError(f"maturity outside [0, {grid[-1]}] years")
    return np.exp(np.interp(t, grid, log_df))


def main() -> None:
    params = pd.read_parquet("data/curves/nss_params.parquet")
    curves = []
    for _, row in params.iterrows():
        curve = bootstrap(row)
        curve.insert(0, "report_date", row["report_date"])
        curves.append(curve)
    zero = pd.concat(curves, ignore_index=True)
    out = Path("data/curves/zero_curves.parquet")
    zero.to_parquet(out, index=False)
    zero["gap_bp"] = (zero["zero_yield"] - zero["par_yield"]) * 1e4
    print(f"{zero['report_date'].nunique()} zero curves, {len(zero)} points -> {out}")
    gaps = zero[zero["maturity_years"].isin([5, 10, 30])].pivot(
        index="report_date", columns="maturity_years", values="gap_bp"
    )
    print("Zero minus par yield (bp):")
    print(gaps.describe().round(1).to_string())


if __name__ == "__main__":
    main()
