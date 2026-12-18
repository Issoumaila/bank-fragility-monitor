import numpy as np
import pytest

from bfm.curves.nss import fit_nss, nss_yield

TENORS = np.array([1 / 12, 0.25, 0.5, 1, 2, 3, 5, 7, 10, 20, 30])


def test_flat_curve_is_its_level():
    fit = fit_nss(TENORS, np.full(len(TENORS), 0.04))
    assert fit["rmse_bp"] < 1e-6
    assert nss_yield(
        [0.5, 10, 30],
        *[fit[k] for k in ("beta0", "beta1", "beta2", "beta3")],
        fit["tau1"],
        fit["tau2"],
    ) == pytest.approx(0.04)


def test_recovers_a_known_curve():
    # Inverted curve, as at end-2022: short rates above long rates.
    true = {
        "beta0": 0.040,
        "beta1": 0.006,
        "beta2": 0.010,
        "beta3": -0.015,
        "tau1": 1.0,
        "tau2": 5.0,
    }
    y = nss_yield(TENORS, **true)
    fit = fit_nss(TENORS, y)
    assert fit["rmse_bp"] < 0.5
    params = [fit[k] for k in ("beta0", "beta1", "beta2", "beta3", "tau1", "tau2")]
    assert nss_yield(TENORS, *params) == pytest.approx(y, abs=1e-4)


def test_short_end_tends_to_beta0_plus_beta1():
    y = nss_yield([1e-6], beta0=0.04, beta1=-0.02, beta2=0.01, beta3=0.01, tau1=1, tau2=5)
    assert y[0] == pytest.approx(0.02, abs=1e-6)


def test_fit_reports_errors_in_basis_points():
    y = np.full(len(TENORS), 0.04)
    y[-1] += 0.0010  # 10 bp kink at 30 years
    fit = fit_nss(TENORS, y)
    assert 0 < fit["max_abs_error_bp"] <= 10
