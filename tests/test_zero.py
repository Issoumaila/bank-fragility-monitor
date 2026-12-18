import numpy as np
import pytest

from bfm.curves.zero import bootstrap, discount_factor

FLAT = {"beta0": 0.04, "beta1": 0.0, "beta2": 0.0, "beta3": 0.0, "tau1": 1.0, "tau2": 5.0}
# Steep curve: short rates near 0, long rates above 4% (as at end-2010).
STEEP = {"beta0": 0.05, "beta1": -0.05, "beta2": 0.0, "beta3": 0.0, "tau1": 3.0, "tau2": 10.0}


def test_par_bonds_reprice_at_par():
    curve = bootstrap(STEEP)
    dfs = curve["discount_factor"].to_numpy()
    for i, coupon in enumerate(curve["par_yield"].to_numpy() / 2):
        price = coupon * dfs[: i + 1].sum() + dfs[i]
        assert price == pytest.approx(1.0, abs=1e-12)


def test_flat_curve_zero_equals_par():
    curve = bootstrap(FLAT)
    assert curve["zero_yield"].to_numpy() == pytest.approx(0.04, abs=1e-12)


def test_steep_curve_zero_above_par_at_long_end():
    curve = bootstrap(STEEP).set_index("maturity_years")
    assert curve.loc[30.0, "zero_yield"] > curve.loc[30.0, "par_yield"]
    assert curve.loc[0.5, "zero_yield"] == pytest.approx(curve.loc[0.5, "par_yield"])


def test_discount_factor_interpolation():
    curve = bootstrap(STEEP)
    assert discount_factor(curve, 0.0) == pytest.approx(1.0)
    assert discount_factor(curve, 10.0) == pytest.approx(
        curve.loc[curve["maturity_years"] == 10.0, "discount_factor"].iloc[0]
    )
    mid = discount_factor(curve, np.array([10.25]))[0]
    assert discount_factor(curve, 10.5) < mid < discount_factor(curve, 10.0)
    with pytest.raises(ValueError, match="outside"):
        discount_factor(curve, 31.0)
