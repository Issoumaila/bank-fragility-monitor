import numpy as np
import pandas as pd
import pytest

from bfm.alm.backtest import END, START, compare, pool_schedule, unrealized_change
from bfm.alm.revalue import load_assumptions, mortgage_flows
from bfm.curves.zero import bootstrap

ASSUMPTIONS = load_assumptions()
LOW = bootstrap({"beta0": 0.02, "beta1": -0.015, "beta2": 0, "beta3": 0, "tau1": 2.0, "tau2": 5.0})
HIGH = bootstrap({"beta0": 0.04, "beta1": 0.005, "beta2": 0, "beta3": 0, "tau1": 2.0, "tau2": 5.0})


def test_pool_schedule_matches_revalue():
    _, flows, balances = pool_schedule(25.0, 0.05, 0.06)
    _, flows2 = mortgage_flows(25.0, 0.05, 0.06)
    assert flows == pytest.approx(flows2)
    assert balances[-1] == pytest.approx(0.0, abs=1e-9)


def test_matured_bucket_has_no_change():
    spec = {"kind": "bullet", "maturity": 0.625}
    assert unrealized_change(LOW, HIGH, spec, ASSUMPTIONS["mortgage"]) == 0.0


def test_rates_up_means_losses_larger_for_long_bonds():
    m = ASSUMPTIONS["mortgage"]
    short = unrealized_change(LOW, HIGH, {"kind": "bullet", "maturity": 2.0}, m)
    long = unrealized_change(LOW, HIGH, {"kind": "bullet", "maturity": 20.0}, m)
    pool = unrealized_change(LOW, HIGH, {"kind": "mortgage", "maturity": 25.0}, m)
    assert long < pool < 0
    assert long < short < 0


def test_compare_on_two_banks():
    buckets = list(ASSUMPTIONS["buckets"])
    rows = []
    for date, gain in ((START, 0.0), (END, -50.0)):
        for idrssd in (1, 2):
            row = {"idrssd": idrssd, "report_date": date, **{b: 100.0 for b in buckets}}
            row.update(afs_fair_value=1000 + gain, afs_amortized_cost=1000.0)
            row.update(htm_fair_value=500.0, htm_amortized_cost=500.0)
            rows.append(row)
    panel = pd.DataFrame(rows)
    zero = pd.concat([LOW.assign(report_date=START), HIGH.assign(report_date=END)])
    result = compare(panel, zero, ASSUMPTIONS)
    assert list(result.index) == [1, 2]
    assert result["reported_change"].tolist() == [-50.0, -50.0]
    assert (result["model_change"] < 0).all()
    assert np.isclose(result.loc[1, "securities_start"], 1400.0)
