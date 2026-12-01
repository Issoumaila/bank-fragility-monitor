from datetime import date

import pytest

from bfm.ingestion.ffiec_bulk import parse_member_name, read_schedule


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