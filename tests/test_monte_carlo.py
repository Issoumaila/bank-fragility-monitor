import numpy as np
import pytest

from bfm.alm.market_risk import scenario_ratios
from bfm.alm.monte_carlo import bucket_ratios_mc, interp_weights, simulate
from bfm.alm.revalue import load_assumptions
from bfm.curves.zero import bootstrap

ASSUMPTIONS = load_assumptions()
CURVE = bootstrap({"beta0": 0.04, "beta1": -0.01, "beta2": 0, "beta3": 0, "tau1": 2.0, "tau2": 5.0})


def test_interp_weights_match_numpy():
    grid = np.array([0.0, 0.5, 1.0, 2.0])
    values = np.array([0.0, -0.01, -0.03, -0.07])
    t = np.array([0.25, 1.0, 1.5, 2.0])
    assert interp_weights(grid, t) @ values == pytest.approx(np.interp(t, grid, values))


def test_vectorized_valuation_matches_scenario_ratios():
    rng = np.random.default_rng(1)
    dz = rng.normal(0, 0.005, (3, len(CURVE)))
    expected = scenario_ratios(CURVE, [(None, row) for row in dz], ASSUMPTIONS)
    assert bucket_ratios_mc(CURVE, dz, ASSUMPTIONS) == pytest.approx(expected, rel=1e-10)


def test_simulation_is_reproducible_and_has_the_right_variance():
    loadings = np.eye(60)[:, :2]
    variances = np.array([4e-4, 1e-4])
    f1, dz1 = simulate(loadings, variances, 20_000)
    f2, _ = simulate(loadings, variances, 20_000)
    assert np.array_equal(f1, f2)  # same seed, same draws
    assert f1.var(axis=0) == pytest.approx(variances, rel=0.05)
    assert dz1[:, 0] == pytest.approx(f1[:, 0])
