"""Coverage audit: which catalog variables are reported, by how many banks, since when."""

import pandas as pd

from bfm.panel.catalog import Variable, load_catalog

GO_THRESHOLD = 0.95  # share of filers that must report a variable over recent quarters
RECENT_QUARTERS = 8


def coverage(panel: pd.DataFrame, catalog: dict[str, Variable]) -> pd.DataFrame:
    """Share of filing banks with a value: one row per quarter, one column per variable."""
    return panel.groupby("report_date")[list(catalog)].agg(lambda s: s.notna().mean())


def summarize(cov: pd.DataFrame) -> pd.DataFrame:
    """First quarter reported, recent coverage and a GO / CHECK / NO-GO verdict per variable."""
    rows = []
    for name in cov.columns:
        share = cov[name]
        reported = share[share > 0]
        recent = share.iloc[-RECENT_QUARTERS:].median()
        if reported.empty:
            verdict = "NO-GO"
        elif recent >= GO_THRESHOLD:
            verdict = "GO"
        else:
            verdict = "CHECK"
        rows.append(
            {
                "variable": name,
                "first_quarter": None if reported.empty else reported.index.min().date(),
                "recent_coverage": round(recent, 3),
                "verdict": verdict,
            }
        )
    return pd.DataFrame(rows)


def both_reported(
    long: pd.DataFrame, catalog: dict[str, Variable], report_date: str | pd.Timestamp
) -> pd.DataFrame:
    """For variables with several candidate codes: banks that fill all of them in one quarter."""
    quarter = long[long["report_date"] == pd.Timestamp(report_date)]
    rows = []
    for var in catalog.values():
        if var.combine != "first" or len(var.candidates) < 2:
            continue
        banks = [set(quarter.loc[quarter["mdrm"] == c, "idrssd"]) for c in var.candidates]
        rows.append(
            {
                "variable": var.name,
                "codes": " / ".join(var.candidates),
                "banks_reporting_all": len(set.intersection(*banks)),
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    catalog = load_catalog()
    panel = pd.read_parquet("data/panel/bank_quarter.parquet")
    long = pd.read_parquet("data/panel/items_long.parquet")
    cov = coverage(panel, catalog)
    cov.to_csv("data/panel/coverage_by_quarter.csv")
    last = cov.index.max()
    print(summarize(cov).to_string(index=False))
    print(f"\nBanks filling every candidate code at {last.date()}:")
    print(both_reported(long, catalog, last).to_string(index=False))


if __name__ == "__main__":
    main()
