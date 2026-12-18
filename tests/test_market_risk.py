import numpy as np
import pandas as pd
import pytest

from bfm.alm.market_risk import (
    curve_changes,
    scenario_ratios,
    sensitivities,
    shifted_curve,
    var_es,
)
from bfm.alm.revalue import load_assumptions
from bfm.curves.zero import bootstrap

ASSUMPTIONS = load_assumptions()
CURVE = bootstrap({"beta0": 0.04, "beta1": -0.01, "beta2": 0, "beta3": 0, "tau1": 2.0, "tau2": 5.0})
D1, D2, D3 = pd.to_datetime(["2021-09-30", "2021-12-31", "2022-03-31"])


def test_var_es_on_a_known_sample():
    losses = np.arange(1.0, 101.0)  # 1, 2, ..., 100
    var, es = var_es(losses)
    assert var == 99.0  # smallest loss with at most 1% of losses above it
    assert es == pytest.approx(np.mean([98.0, 99.0, 100.0]))


def test_shifted_curve_without_change_is_today():
    same = shifted_curve(CURVE, np.zeros(len(CURVE)))
    assert same["discount_factor"].to_numpy() == pytest.approx(CURVE["discount_factor"])


def test_no_change_no_loss_and_rates_up_means_losses():
    zero_change = [(D2, np.zeros(len(CURVE)))]
    assert scenario_ratios(CURVE, zero_change, ASSUMPTIONS) == pytest.approx(1.0)
    up = [(D2, np.full(len(CURVE), 0.01))]
    assert (scenario_ratios(CURVE, up, ASSUMPTIONS) <= 1.0).all()


def test_curve_changes_never_look_ahead():
    zero = pd.concat([CURVE.assign(report_date=d) for d in (D1, D2, D3)])
    changes = curve_changes(zero, until=D2)
    assert [date for date, _ in changes] == [D2]  # the change into 2022-03-31 is excluded


def test_ten_year_bond_duration_close_to_eight():
    buckets = list(ASSUMPTIONS["buckets"])
    only_10y = {b: [0.0] for b in buckets} | {"sec_other_5y_15y": [100.0]}
    panel = pd.DataFrame({"idrssd": [1], "report_date": [D2], **only_10y})
    sens = sensitivities(panel, CURVE.assign(report_date=D2), ASSUMPTIONS)
    assert sens.loc[0, "dv01"] > 0
    assert 7.5 < sens.loc[0, "duration"] < 8.5
