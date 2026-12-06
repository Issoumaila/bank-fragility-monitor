"""Build the bank x quarter panel from the raw Parquet zone with DuckDB."""

from pathlib import Path

import duckdb
import pandas as pd
import pyarrow.parquet as pq

from bfm.panel.catalog import Variable, load_catalog


def schedule_files(raw_dir: str | Path) -> list[Path]:
    """Every schedule Parquet file of every quarter, except the panel of reporters."""
    return sorted(p for p in Path(raw_dir).glob("report_date=*/*.parquet") if p.stem != "POR")


def extract_items(raw_dir: str | Path, codes: list[str]) -> pd.DataFrame:
    """Long table (idrssd, report_date, mdrm, value) for the requested MDRM codes.

    Each file is read with its own columns, since the form changes over time.
    Empty and non-numeric cells are dropped.
    """
    wanted = set(codes)
    con = duckdb.connect()
    frames = []
    for path in schedule_files(raw_dir):
        cols = [c for c in pq.read_schema(path).names if c in wanted]
        if not cols:
            continue
        select = ", ".join(f'CAST("{c}" AS VARCHAR) AS "{c}"' for c in cols)
        on = ", ".join(f'"{c}"' for c in cols)
        sql = f"""
            SELECT CAST(idrssd AS BIGINT) AS idrssd,
                   CAST(report_date AS DATE) AS report_date,
                   mdrm,
                   TRY_CAST(value AS DOUBLE) AS value
            FROM (
                UNPIVOT (SELECT idrssd, report_date, {select} FROM read_parquet(?))
                ON {on} INTO NAME mdrm VALUE value
            )
        """
        frame = con.execute(sql, [str(path)]).df()
        frame["mdrm"] = pd.Categorical(frame["mdrm"], categories=sorted(wanted))
        frames.append(frame)
    con.close()
    long = pd.concat(frames, ignore_index=True).dropna(subset=["value"])
    return long.drop_duplicates(subset=["idrssd", "report_date", "mdrm"])


def load_universe(raw_dir: str | Path) -> pd.DataFrame:
    """Every (idrssd, report_date) that filed a Call Report, from the POR files."""
    frames = []
    for path in sorted(Path(raw_dir).glob("report_date=*/POR.parquet")):
        frames.append(pd.read_parquet(path, columns=["idrssd", "report_date"]))
    universe = pd.concat(frames, ignore_index=True)
    universe["idrssd"] = universe["idrssd"].astype("int64")
    universe["report_date"] = pd.to_datetime(universe["report_date"])
    return universe


def build_panel(
    long: pd.DataFrame, catalog: dict[str, Variable], universe: pd.DataFrame
) -> pd.DataFrame:
    """One row per (idrssd, report_date) of the universe, one column per catalog variable."""
    wide = long.pivot_table(
        index=["idrssd", "report_date"], columns="mdrm", values="value", aggfunc="first"
    )
    panel = pd.DataFrame(index=wide.index)
    for var in catalog.values():
        present = [c for c in var.candidates if c in wide.columns]
        if not present:
            panel[var.name] = float("nan")
        elif var.combine == "sum":
            panel[var.name] = wide[present].sum(axis=1, min_count=1)
        else:
            panel[var.name] = wide[present].bfill(axis=1).iloc[:, 0]
    panel = panel.reset_index()
    panel["report_date"] = pd.to_datetime(panel["report_date"])
    panel = universe.merge(panel, on=["idrssd", "report_date"], how="left", validate="one_to_one")
    return panel.sort_values(["report_date", "idrssd"]).reset_index(drop=True)


def main() -> None:
    catalog = load_catalog()
    codes = sorted({c for var in catalog.values() for c in var.candidates})
    long = extract_items("data/raw_parquet", codes)
    panel = build_panel(long, catalog, load_universe("data/raw_parquet"))
    out_dir = Path("data/panel")
    out_dir.mkdir(parents=True, exist_ok=True)
    long.to_parquet(out_dir / "items_long.parquet", index=False)
    panel.to_parquet(out_dir / "bank_quarter.parquet", index=False)
    print(
        f"items: {len(long):,} rows | panel: {panel.shape[0]:,} bank-quarters x {panel.shape[1]} columns"
    )


if __name__ == "__main__":
    main()
