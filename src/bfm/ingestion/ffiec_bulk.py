"""Load FFIEC Call Report bulk files (tab-delimited) into clean DataFrames."""

import re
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