import zipfile
from datetime import date

import pandas as pd
import pytest

from bfm.ingestion.ffiec_bulk import (
    load_all,
    load_quarter,
    merge_parts,
    parse_member_name,
    quarter_ends,
    read_schedule,
)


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


BULK_FILES = {
    "FFIEC CDR Call Bulk POR 12312022.txt": "IDRSSD\tFinancial Institution Name\n37\tBANK A\n242\tBANK B\n",
    "FFIEC CDR Call Schedule RC 12312022.txt": '"IDRSSD"\tRCON2170\t\n\tTOTAL ASSETS\t\n37\t100\t\n242\t200\t\n',
    "FFIEC CDR Call Schedule RCB 12312022(1 of 2).txt": "IDRSSD\tRCON1754\n\tHTM\n37\t10\n242\t20\n",
    "FFIEC CDR Call Schedule RCB 12312022(2 of 2).txt": "IDRSSD\tRCON1771\n\tHTM FV\n242\t19\n37\t9\n",
    "Readme.txt": "not data\n",
}


def make_zip(tmp_path, files):
    """Construit un faux zip FFIEC dans un dossier temporaire."""
    path = tmp_path / "bulk.zip"
    with zipfile.ZipFile(path, "w") as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    return path


def test_load_quarter_writes_one_parquet_per_schedule(tmp_path):
    written = load_quarter(make_zip(tmp_path, BULK_FILES), tmp_path / "out")
    assert [p.name for p in written] == ["POR.parquet", "RC.parquet", "RCB.parquet"]
    assert written[0].parent.name == "report_date=2022-12-31"


def test_load_quarter_merges_split_schedules(tmp_path):
    load_quarter(make_zip(tmp_path, BULK_FILES), tmp_path / "out")
    rcb = pd.read_parquet(tmp_path / "out" / "report_date=2022-12-31" / "RCB.parquet")
    rcb = rcb.set_index("idrssd")
    assert list(rcb.columns) == ["report_date", "RCON1754", "RCON1771"]
    assert rcb.loc["37", "RCON1771"] == "9"


def test_load_quarter_rejects_mixed_dates(tmp_path):
    files = {
        **BULK_FILES,
        "FFIEC CDR Call Schedule RCA 03312023.txt": "IDRSSD\tRCON0071\n\tX\n37\t1\n",
    }
    with pytest.raises(ValueError, match="one report date"):
        load_quarter(make_zip(tmp_path, files), tmp_path / "out")


def test_load_quarter_skips_free_text_schedule(tmp_path):
    narr = "IDRSSD\tTEXT\n\tX\n37\tok\n242\ta\tb\tc\n"
    files = {**BULK_FILES, "FFIEC CDR Call Schedule NARR 12312022.txt": narr}
    written = load_quarter(make_zip(tmp_path, files), tmp_path / "out")
    assert "NARR.parquet" not in [p.name for p in written]


def test_load_quarter_error_names_the_file(tmp_path):
    broken = "IDRSSD\tRCON0071\n\tX\n37\t1\n242\t2\t3\t4\n"
    files = {**BULK_FILES, "FFIEC CDR Call Schedule RCA 12312022.txt": broken}
    with pytest.raises(ValueError, match="RCA 12312022"):
        load_quarter(make_zip(tmp_path, files), tmp_path / "out")


def test_quarter_ends_crosses_year():
    assert quarter_ends(date(2022, 9, 30), date(2023, 3, 31)) == [
        date(2022, 9, 30),
        date(2022, 12, 31),
        date(2023, 3, 31),
    ]


def quarter_files(mmddyyyy):
    """Un trimestre minimal : la liste des banques et un schedule."""
    return {
        f"FFIEC CDR Call Bulk POR {mmddyyyy}.txt": "IDRSSD\tFinancial Institution Name\n37\tA\n242\tB\n",
        f"FFIEC CDR Call Schedule RC {mmddyyyy}.txt": "IDRSSD\tRCON2170\n\tTA\n37\t100\n242\t200\n",
    }


def write_zip(path, files):
    with zipfile.ZipFile(path, "w") as zf:
        for name, text in files.items():
            zf.writestr(name, text)


def test_load_all_writes_manifest(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    for d in ["09302022", "12312022"]:
        write_zip(raw / f"q{d}.zip", quarter_files(d))
    manifest = load_all(raw, tmp_path / "out")
    assert manifest["report_date"].tolist() == ["2022-09-30", "2022-12-31"]
    assert manifest["n_banks"].tolist() == [2, 2]
    assert (tmp_path / "out" / "manifest.csv").exists()


def test_load_all_detects_missing_quarter(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    for d in ["09302022", "03312023"]:  # le 31/12/2022 manque volontairement
        write_zip(raw / f"q{d}.zip", quarter_files(d))
    with pytest.raises(ValueError, match="2022-12-31"):
        load_all(raw, tmp_path / "out")
