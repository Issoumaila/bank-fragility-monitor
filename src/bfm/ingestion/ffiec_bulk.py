"""Load FFIEC Call Report bulk files (tab-delimited) into clean DataFrames."""

import re
import zipfile
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

import pandas as pd

MEMBER_RE = re.compile(
    r"FFIEC CDR Call (?:Schedule (?P<schedule>\w+)|Bulk (?P<bulk>POR)) (?P<date>\d{8})"
)

# Schedules with free-text fields: tabs typed inside the text break the tab-delimited layout.
# Full scan of 2001-2026 (103 quarters): NARR fails, plus RIE (2004-06-30, 2010-06-30,
# 2013-12-31) and RCG (2006-12-31). No module uses them, so they are excluded whole.
EXCLUDED_SCHEDULES = {"NARR", "RCG", "RIE"}


def parse_member_name(name: str) -> tuple[str, date] | None:
    """Return (schedule, report date) from a bulk file name, or None if it is not a data file."""
    m = MEMBER_RE.search(name)
    if m is None:
        return None
    schedule = m["schedule"] or m["bulk"]
    report_date = datetime.strptime(m["date"], "%m%d%Y").date()
    return schedule, report_date


def read_schedule(path: str | Path) -> pd.DataFrame:
    """Read one schedule file: drop the description row and the empty trailing column."""
    df = pd.read_csv(path, sep="\t", dtype=str, encoding="cp1252")
    df.columns = df.columns.str.strip('"')
    df = df.rename(columns={"IDRSSD": "idrssd"})
    df = df.loc[:, ~df.columns.str.startswith("Unnamed")]
    df = df[df["idrssd"].notna()]
    if df["idrssd"].duplicated().any():
        raise ValueError("duplicate IDRSSD in schedule file")
    return df.reset_index(drop=True)


def merge_parts(parts: list[pd.DataFrame]) -> pd.DataFrame:
    """Join the parts of a split schedule ("1 of 2", "2 of 2"...) on idrssd."""
    merged = parts[0]
    for part in parts[1:]:
        merged = merged.merge(part, on="idrssd", how="outer", validate="one_to_one")
    return merged


def load_quarter(zip_path: str | Path, out_dir: str | Path) -> list[Path]:
    """Write each schedule of a quarterly bulk zip to out_dir/report_date=YYYY-MM-DD/<SCHEDULE>.parquet."""
    parts = defaultdict(list)  # schedule -> its parts, in file order
    report_dates = set()
    with zipfile.ZipFile(zip_path) as zf:
        for name in sorted(zf.namelist()):
            info = parse_member_name(name)
            if info is None:
                continue
            schedule, report_date = info
            if schedule in EXCLUDED_SCHEDULES:
                continue
            report_dates.add(report_date)
            try:
                with zf.open(name) as f:
                    parts[schedule].append(read_schedule(f))
            except Exception as e:
                raise ValueError(f"{Path(zip_path).name} / {name}: {e}") from e

    if len(report_dates) != 1:
        raise ValueError(f"expected one report date in {zip_path}, found {sorted(report_dates)}")
    report_date = report_dates.pop()

    target_dir = Path(out_dir) / f"report_date={report_date.isoformat()}"
    target_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for schedule, dfs in parts.items():
        df = merge_parts(dfs)
        df.insert(1, "report_date", report_date.isoformat())
        path = target_dir / f"{schedule}.parquet"
        df.to_parquet(path, index=False)
        written.append(path)
    return sorted(written)


def quarter_ends(start: date, end: date) -> list[date]:
    """All calendar quarter-end dates from start to end, inclusive."""
    dates = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        last_day = 31 if month in (3, 12) else 30
        dates.append(date(year, month, last_day))
        month += 3
        if month > 12:
            month, year = month - 12, year + 1
    return dates


def load_all(raw_dir: str | Path, out_dir: str | Path) -> pd.DataFrame:
    """Load every quarterly zip of raw_dir, write a manifest, and fail if a quarter is missing."""
    rows = []
    for zip_path in sorted(Path(raw_dir).glob("*.zip")):
        written = load_quarter(zip_path, out_dir)
        quarter_dir = written[0].parent
        por = pd.read_parquet(quarter_dir / "POR.parquet")
        rows.append(
            {
                "report_date": quarter_dir.name.removeprefix("report_date="),
                "zip": zip_path.name,
                "n_schedules": len(written),
                "n_banks": len(por),
            }
        )
    manifest = pd.DataFrame(rows).sort_values("report_date").reset_index(drop=True)
    manifest.to_csv(Path(out_dir) / "manifest.csv", index=False)

    first = date.fromisoformat(manifest["report_date"].iloc[0])
    last = date.fromisoformat(manifest["report_date"].iloc[-1])
    expected = {d.isoformat() for d in quarter_ends(first, last)}
    missing = sorted(expected - set(manifest["report_date"]))
    if missing:
        raise ValueError(f"missing quarters: {missing}")
    return manifest


def main() -> None:
    manifest = load_all("data/raw", "data/raw_parquet")
    print(manifest.to_string(index=False))


if __name__ == "__main__":
    main()
