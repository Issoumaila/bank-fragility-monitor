"""Load one FFIEC Call Report schedule file (tab-delimited) into a clean DataFrame."""

from pathlib import Path

import pandas as pd


def read_schedule(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(path, sep="\t", dtype=str, encoding="cp1252")
    df.columns = [c.strip('"') for c in df.columns]
    df = df.rename(columns={"IDRSSD": "idrssd"})
    df = df.loc[:, ~df.columns.str.startswith("Unnamed")]
    df = df[df["idrssd"].notna()]
    if df["idrssd"].duplicated().any():
        raise ValueError("duplicate IDRSSD in schedule file")

    return df.reset_index(drop=True)