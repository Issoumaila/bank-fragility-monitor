import pandas as pd

from bfm.panel.catalog import Variable
from bfm.panel.coverage import both_reported, coverage, summarize

CATALOG = {
    "total_assets": Variable("total_assets", ("RCFD2170", "RCON2170")),
    "uninsured": Variable("uninsured", ("RCON5597",)),
    "never": Variable("never", ("RCONZZZZ",)),
}

PANEL = pd.DataFrame(
    {
        "idrssd": [37, 242, 37, 242],
        "report_date": pd.to_datetime(["2022-09-30", "2022-09-30", "2022-12-31", "2022-12-31"]),
        "total_assets": [1000.0, 50.0, 1010.0, 51.0],
        "uninsured": [None, None, 600.0, None],
        "never": [None, None, None, None],
    }
)


def test_coverage_is_share_of_filers():
    cov = coverage(PANEL, CATALOG)
    assert cov.loc[pd.Timestamp("2022-12-31"), "uninsured"] == 0.5
    assert cov.loc[pd.Timestamp("2022-09-30"), "uninsured"] == 0.0


def test_summarize_verdicts():
    summary = summarize(coverage(PANEL, CATALOG)).set_index("variable")
    assert summary.loc["total_assets", "verdict"] == "GO"
    assert summary.loc["uninsured", "verdict"] == "CHECK"
    assert str(summary.loc["uninsured", "first_quarter"]) == "2022-12-31"
    assert summary.loc["never", "verdict"] == "NO-GO"


def test_both_reported_counts_banks_filling_every_code():
    long = pd.DataFrame(
        {
            "idrssd": [37, 37, 242],
            "report_date": pd.to_datetime(["2022-12-31"] * 3),
            "mdrm": ["RCFD2170", "RCON2170", "RCON2170"],
            "value": [1010.0, 900.0, 51.0],
        }
    )
    both = both_reported(long, CATALOG, "2022-12-31").set_index("variable")
    assert both.loc["total_assets", "banks_reporting_all"] == 1
