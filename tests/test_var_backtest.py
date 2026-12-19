import math

import numpy as np
import pandas as pd
import pytest

from bfm.alm.revalue import load_assumptions
from bfm.alm.var_backtest import backtest, kupiec
from bfm.curves.zero import bootstrap

ASSUMPTIONS = load_assumptions()


def test_kupiec():
    lr, p = kupiec(100, 1)  # exactly the expected rate
    assert lr == pytest.approx(0.0, abs=1e-12) and p == pytest.approx(1.0)
    assert kupiec(100, 5)[1] < 0.05  # five times too many exceedances: rejected
    assert kupiec(80, 0)[1] > 0.05  # none in 80 quarters: not rejected
    assert math.erfc(math.sqrt(3.841 / 2)) == pytest.approx(0.05, abs=1e-3)


def test_backtest_flags_a_rate_jump():
    dates = pd.date_range("2001-03-31", "2008-12-31", freq="QE")
    rng = np.random.default_rng(3)
    levels = 0.04 + np.cumsum(rng.normal(0, 0.001, len(dates)))
    levels[-1] = levels[-2] + 0.03  # +300 bp in the last quarter
    zero = pd.concat(
        bootstrap(
            {"beta0": lv, "beta1": -0.01, "beta2": 0, "beta3": 0, "tau1": 2.0, "tau2": 5.0}
        ).assign(report_date=d)
        for lv, d in zip(levels, dates, strict=True)
    )
    amounts = pd.DataFrame(100.0, index=dates, columns=list(ASSUMPTIONS["buckets"]))
    result = backtest(zero, amounts, ASSUMPTIONS).set_index("report_date")
    last = result.loc[dates[-2]]  # VaR set at the start of the jump quarter
    assert last["realized_loss"] > last[["historical", "parametric", "monte_carlo"]].max()
    calm = result.drop(index=dates[-2])  # ordinary quarters: at most one exceedance
    assert (calm["realized_loss"] > calm["parametric"]).sum() <= 1
