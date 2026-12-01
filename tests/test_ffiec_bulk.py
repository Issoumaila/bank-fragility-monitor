from datetime import date

import pandas as pd
import pytest

from bfm.ingestion.ffiec_bulk import merge_parts, parse_member_name, read_schedule


def write(tmp_path, text):
    """Écrit un faux fichier FFIEC dans un dossier temporaire et renvoie son chemin."""
    path = tmp_path / "schedule.txt"
    path.write_text(text, encoding="cp1252")
    return path


def test_drops_description_row(tmp_path):
    path = write(tmp_path, '"IDRSSD"\tRCON2170\n\t"TOTAL ASSETS"\n37\t100\n242\t200\n')
    df = read_schedule(path)
    assert df["idrssd"].tolist() == ["37", "242"]


def test_drops_empty_trailing_column(tmp_path):
    path = write(tmp_path, '"IDRSSD"\tRCON2170\t\n\t"TOTAL ASSETS"\t\n37\t100\t\n')
    df = read_schedule(path)
    assert list(df.columns) == ["idrssd", "RCON2170"]


def test_empty_cells_become_missing(tmp_path):
    path = write(tmp_path, '"IDRSSD"\tRCFD2170\tRCON2170\n\tTA\tTA\n37\t\t100\n')
    df = read_schedule(path)
    assert df["RCFD2170"].isna().all()
    assert df.loc[0, "RCON2170"] == "100"


def test_rejects_duplicate_banks(tmp_path):
    path = write(tmp_path, '"IDRSSD"\tRCON2170\n\tTA\n37\t100\n37\t200\n')
    with pytest.raises(ValueError, match="duplicate"):
        read_schedule(path)


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("FFIEC CDR Call Schedule RC 12312022.txt", ("RC", date(2022, 12, 31))),
        ("FFIEC CDR Call Schedule RCB 12312022(1 of 2).txt", ("RCB", date(2022, 12, 31))),
        ("FFIEC CDR Call Bulk POR 03312001.txt", ("POR", date(2001, 3, 31))),
        ("Readme.txt", None),
    ],
)
def test_parse_member_name(name, expected):
    assert parse_member_name(name) == expected


def test_merge_parts_joins_on_idrssd():
    part1 = pd.DataFrame({"idrssd": ["37", "242"], "RCFD1754": ["300", None]})
    part2 = pd.DataFrame({"idrssd": ["242", "37"], "RCFD1771": ["9", "250"]})
    merged = merge_parts([part1, part2]).set_index("idrssd")
    assert list(merged.columns) == ["RCFD1754", "RCFD1771"]
    assert merged.loc["37", "RCFD1771"] == "250"


def test_merge_parts_single_part_unchanged():
    part = pd.DataFrame({"idrssd": ["37"], "RCON2170": ["100"]})
    assert merge_parts([part]).equals(part)