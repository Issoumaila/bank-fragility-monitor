import numpy as np
import pytest

from bfm.alm.parametric import ES_MULT, Z_VAR, delta_normal, factor_sensitivities, pca
from bfm.alm.revalue import load_assumptions
from bfm.curves.zero import bootstrap

ASSUMPTIONS = load_assumptions()
CURVE = bootstrap({"beta0": 0.04, "beta1": -0.01, "beta2": 0, "beta3": 0, "tau1": 2.0, "tau2": 5.0})


def test_normal_multipliers():
    assert Z_VAR == pytest.approx(2.326, abs=1e-3)
    assert ES_MULT == pytest.approx(2.338, abs=1e-3)  # ES 97.5% is close to VaR 99%


def test_pca_finds_a_single_level_factor():
    rng = np.random.default_rng(0)
    level = np.ones(60) / np.sqrt(60)
    changes = np.outer(rng.normal(0, 0.005, 200), level) + rng.normal(0, 1e-5, (200, 60))
    loadings, _, share = pca(changes)
    assert share[0] > 0.99
    assert loadings[:, 0] == pytest.approx(level, abs=1e-3)  # sign: loadings sum positive


def test_level_factor_hurts_long_bonds_more():
    level = np.ones((len(CURVE), 1)) / np.sqrt(len(CURVE))
    sens = factor_sensitivities(CURVE, level, ASSUMPTIONS)[:, 0]
    names = list(ASSUMPTIONS["buckets"])
    assert sens[names.index("sec_other_over_15y")] < sens[names.index("sec_other_1y_3y")] < 0


def test_delta_normal_on_one_factor():
    var, es = delta_normal(np.array([[2.0, 0.0, 0.0]]), np.array([4.0, 1.0, 1.0]))
    assert var[0] == pytest.approx(Z_VAR * 4.0)  # sigma = 2 x sqrt(4)
    assert es[0] == pytest.approx(ES_MULT * 4.0)
