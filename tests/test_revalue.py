import numpy as np
import pandas as pd
import pytest

from bfm.alm.revalue import (
    bucket_ratios,
    bullet_ratio,
    load_assumptions,
    mortgage_flows,
    mortgage_ratio,
    revalue,
)
from bfm.curves.zero import bootstrap

CURVE = bootstrap(
    {"beta0": 0.04, "beta1": -0.01, "beta2": 0.0, "beta3": 0.0, "tau1": 2.0, "tau2": 5.0}
)
ASSUMPTIONS = load_assumptions()


def test_no_shock_no_change():
    ratios = bucket_ratios(CURVE, 0.0, ASSUMPTIONS)
    assert len(ratios) == 14
    assert list(ratios.values()) == pytest.approx([1.0] * 14)


def test_ten_year_bond_loses_about_its_duration():
    # A 10-year par bond near 4% has a duration close to 8: about -8% for +100 bp.
    assert 0.90 < bullet_ratio(CURVE, 10.0, 0.01) < 0.94


def test_mortgage_flows_repay_the_balance():
    _, flows = mortgage_flows(25.0, 0.0, 0.06)  # zero rate: flows are pure principal
    assert flows.sum() == pytest.approx(1.0)


def test_prepaying_pool_loses_less_than_a_long_bond():
    mortgage = ASSUMPTIONS["mortgage"]
    pool = mortgage_ratio(CURVE, 25.0, 0.02, mortgage)
    faster = mortgage_ratio(CURVE, 25.0, 0.02, {**mortgage, "cpr": 0.20})
    assert bullet_ratio(CURVE, 20.0, 0.02) < pool < faster < 1


def test_revalue_keeps_unknown_banks_unknown():
    buckets = list(ASSUMPTIONS["buckets"])
    date = pd.Timestamp("2021-12-31")
    panel = pd.DataFrame(
        {"idrssd": [1, 2], "report_date": [date, date], **{b: [100.0, np.nan] for b in buckets}}
    )
    zero = CURVE.assign(report_date=date)
    result = revalue(panel, zero, {**ASSUMPTIONS, "shocks_bp": [100]})
    known, unknown = result.iloc[0], result.iloc[1]
    assert known["securities"] == pytest.approx(1400.0)
    assert known["value_change"] < 0
    assert np.isnan(unknown["value_change"])
