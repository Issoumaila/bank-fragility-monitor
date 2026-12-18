import pandas as pd
import pytest

from bfm.curves.treasury import TENORS, curves_at, read_fred_csv

HEADER = "observation_date," + ",".join(TENORS)


def write_csv(tmp_path, rows):
    path = tmp_path / "fred.csv"
    path.write_text(HEADER + "\n" + "\n".join(rows) + "\n")
    return path


def full_row(date, level="4.00"):
    return date + "," + ",".join([level] * len(TENORS))


def test_read_fred_csv_converts_percent_and_drops_empty(tmp_path):
    path = write_csv(tmp_path, [full_row("2022-12-30"), "2022-12-29,," + ",".join(["3.50"] * 10)])
    long = read_fred_csv(path)
    assert len(long) == 11 + 10  # empty 1-month value dropped
    assert long["par_yield"].iloc[0] == pytest.approx(0.04)
    assert long["tenor_years"].max() == 30


def test_read_fred_csv_rejects_missing_series(tmp_path):
    path = tmp_path / "fred.csv"
    path.write_text("observation_date,DGS10\n2022-12-30,3.88\n")
    with pytest.raises(ValueError, match="unexpected columns"):
        read_fred_csv(path)


def test_curves_at_uses_last_curve_before_holiday(tmp_path):
    # 2002-03-29 (Good Friday): bond market closed, every value empty.
    path = write_csv(tmp_path, [full_row("2002-03-28"), "2002-03-29" + "," * len(TENORS)])
    curves = curves_at(read_fred_csv(path), [pd.Timestamp("2002-03-31")])
    assert (curves["curve_date"] == pd.Timestamp("2002-03-28")).all()
    assert len(curves) == len(TENORS)


def test_curves_at_fails_when_no_recent_curve(tmp_path):
    path = write_csv(tmp_path, [full_row("2002-03-01")])
    with pytest.raises(ValueError, match="no usable Treasury curve"):
        curves_at(read_fred_csv(path), [pd.Timestamp("2002-03-31")])
