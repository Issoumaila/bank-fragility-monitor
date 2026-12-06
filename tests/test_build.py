import math

import pandas as pd
import pytest

from bfm.panel.build import build_panel, extract_items, load_universe
from bfm.panel.catalog import Variable


def write(raw, date, schedule, df):
    d = raw / f"report_date={date}"
    d.mkdir(parents=True, exist_ok=True)
    df.insert(1, "report_date", date)
    df.to_parquet(d / f"{schedule}.parquet", index=False)


@pytest.fixture
def raw(tmp_path):
    raw = tmp_path / "raw_parquet"
    write(raw, "2022-12-31", "POR", pd.DataFrame({"idrssd": ["37", "242", "999"]}))
    write(
        raw,
        "2022-12-31",
        "RC",
        pd.DataFrame(
            {
                "idrssd": ["37", "242", "999"],
                "RCFD2170": ["1000", None, None],
                "RCON2170": [None, "50", None],
                "RCON2200": ["800", "40", None],
            }
        ),
    )
    write(
        raw, "2022-12-31", "RCO", pd.DataFrame({"idrssd": ["37", "242"], "RCON5597": [None, None]})
    )
    return raw


CATALOG = {
    "total_assets": Variable("total_assets", ("RCFD2170", "RCON2170")),
    "deposits": Variable("deposits", ("RCON2200",)),
    "uninsured": Variable("uninsured", ("RCON5597",)),
}


def test_extract_items_long_and_numeric(raw):
    long = extract_items(raw, ["RCFD2170", "RCON2170", "RCON5597"])
    assert list(long.columns) == ["idrssd", "report_date", "mdrm", "value"]
    assert len(long) == 2
    assert long["value"].dtype == "float64"


def test_build_panel_keeps_every_filer(raw):
    long = extract_items(raw, ["RCFD2170", "RCON2170", "RCON2200", "RCON5597"])
    panel = build_panel(long, CATALOG, load_universe(raw)).set_index("idrssd")
    assert list(panel.index) == [37, 242, 999]
    assert panel.loc[37, "total_assets"] == 1000
    assert panel.loc[242, "total_assets"] == 50
    assert math.isnan(panel.loc[999, "total_assets"])
    assert panel["uninsured"].isna().all()
