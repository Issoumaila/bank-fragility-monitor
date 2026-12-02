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


def parse_member_name(name: str) -> tuple[str, date] | None:
    """Return (schedule, report date) from a bulk file name, or None if it is not a data file."""
    m = MEMBER_RE.search(name)
    if m is None:
        return None
    schedule = m["schedule"] or m["bulk"]
    report_date = datetime.strptime(m["date"], "%m%d%Y").date()
    return schedule, report_date


def read_schedule(path: str | Path) -> pd.DataFrame:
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
# Free-text schedules: tabs inside the text break the tab-delimited layout; no module uses them.
EXCLUDED_SCHEDULES = {"NARR"}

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