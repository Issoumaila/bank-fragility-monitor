"""Treasury par yield curve (CMT) at each Call Report date, from FRED daily series."""

from pathlib import Path

import pandas as pd

# FRED series id -> maturity in years. Constant Maturity Treasury (CMT) par yields, in percent.
TENORS = {
    "DGS1MO": 1 / 12,
    "DGS3MO": 0.25,
    "DGS6MO": 0.5,
    "DGS1": 1.0,
    "DGS2": 2.0,
    "DGS3": 3.0,
    "DGS5": 5.0,
    "DGS7": 7.0,
    "DGS10": 10.0,
    "DGS20": 20.0,
    "DGS30": 30.0,
}
MIN_TENORS = 8  # a curve with fewer points is not fitted reliably
MAX_LAG_DAYS = 7  # the curve may be a few days before the report date (holidays), not more


def read_fred_csv(path: Path) -> pd.DataFrame:
    """Read a FRED multi-series CSV into long format: one row per date and tenor."""
    raw = pd.read_csv(path)
    missing = set(TENORS) - set(raw.columns)
    if "observation_date" not in raw.columns or missing:
        raise ValueError(f"{path}: unexpected columns, missing {sorted(missing)}")
    long = raw.melt(id_vars="observation_date", var_name="series", value_name="par_yield_pct")
    long = long[long["series"].isin(TENORS)]
    long["par_yield_pct"] = pd.to_numeric(long["par_yield_pct"], errors="coerce")
    long = long.dropna(subset=["par_yield_pct"])
    long["curve_date"] = pd.to_datetime(long["observation_date"])
    long["tenor_years"] = long["series"].map(TENORS)
    long["par_yield"] = long["par_yield_pct"] / 100
    return long[["curve_date", "series", "tenor_years", "par_yield"]].reset_index(drop=True)


def curves_at(long: pd.DataFrame, report_dates: list[pd.Timestamp]) -> pd.DataFrame:
    """For each report date, the last curve on or before it with at least MIN_TENORS points."""
    counts = long.groupby("curve_date").size()
    usable = counts[counts >= MIN_TENORS].index
    rows = []
    for report_date in sorted(report_dates):
        candidates = usable[usable <= report_date]
        if len(candidates) == 0 or (report_date - candidates.max()).days > MAX_LAG_DAYS:
            raise ValueError(
                f"no usable Treasury curve within {MAX_LAG_DAYS} days of {report_date:%Y-%m-%d}"
            )
        curve = long[long["curve_date"] == candidates.max()].copy()
        curve.insert(0, "report_date", report_date)
        rows.append(curve)
    return pd.concat(rows, ignore_index=True).sort_values(["report_date", "tenor_years"])


def main() -> None:
    long = read_fred_csv(Path("data/raw/treasury/fred_treasury_cmt.csv"))
    panel = pd.read_parquet("data/panel/bank_quarter.parquet", columns=["report_date"])
    report_dates = list(pd.to_datetime(panel["report_date"].drop_duplicates()))
    curves = curves_at(long, report_dates)
    out = Path("data/curves/treasury_par.parquet")
    out.parent.mkdir(parents=True, exist_ok=True)
    curves.to_parquet(out, index=False)
    lagged = curves[curves["report_date"] != curves["curve_date"]].drop_duplicates("report_date")
    print(f"{curves['report_date'].nunique()} curves, {len(curves)} points -> {out}")
    print(f"{len(lagged)} report dates use an earlier curve:")
    print(lagged[["report_date", "curve_date"]].to_string(index=False))


if __name__ == "__main__":
    main()
