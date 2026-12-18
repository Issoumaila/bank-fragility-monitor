"""Rate-shock losses on securities compared with each bank's tier 1 capital."""

from pathlib import Path

import numpy as np
import pandas as pd

SVB = 802866
DATE = pd.Timestamp("2021-12-31")


def capital_impact(shocks: pd.DataFrame, panel: pd.DataFrame) -> pd.DataFrame:
    """Loss as a share of tier 1 capital, per bank, quarter and shock.

    Tier 1 is populated at every quarter 2001-2026 (CET1 only from 2015). A bank with missing
    or non-positive tier 1 gets an unknown ratio, not an infinite or negative one.
    """
    df = shocks.merge(
        panel[["idrssd", "report_date", "total_assets", "tier1_capital"]],
        on=["idrssd", "report_date"],
        how="left",
        validate="many_to_one",
    )
    tier1 = df["tier1_capital"].where(df["tier1_capital"] > 0)
    df["loss_to_tier1"] = -df["value_change"] / tier1
    df["tier1_wiped_out"] = (df["loss_to_tier1"] >= 1).where(df["loss_to_tier1"].notna())
    return df


def main() -> None:
    shocks = pd.read_parquet("data/alm/rate_shock.parquet")
    panel = pd.read_parquet(
        "data/panel/bank_quarter.parquet",
        columns=["idrssd", "report_date", "total_assets", "tier1_capital"],
    )
    result = capital_impact(shocks, panel)
    out = Path("data/alm/capital_impact.parquet")
    result.to_parquet(out, index=False)
    print(f"{len(result):,} rows -> {out}")
    day = result[(result["report_date"] == DATE) & result["loss_to_tier1"].notna()]
    rows = []
    for shock_bp, g in day.groupby("shock_bp"):
        wiped = g[g["loss_to_tier1"] >= 1]
        svb = g.loc[g["idrssd"] == SVB, "loss_to_tier1"]
        rows.append(
            {
                "shock_bp": shock_bp,
                "banks": len(g),
                "median_loss_to_tier1": g["loss_to_tier1"].median(),
                "over_half": int((g["loss_to_tier1"] >= 0.5).sum()),
                "wiped_out": len(wiped),
                "wiped_assets_bn": wiped["total_assets"].sum() / 1e6,
                "svb_loss_to_tier1": svb.iloc[0] if len(svb) else np.nan,
                "svb_percentile": (g["loss_to_tier1"] < svb.iloc[0]).mean() if len(svb) else np.nan,
            }
        )
    print(f"At {DATE:%Y-%m-%d}, loss on securities as a share of tier 1 capital:")
    print(pd.DataFrame(rows).round(3).to_string(index=False))


if __name__ == "__main__":
    main()
