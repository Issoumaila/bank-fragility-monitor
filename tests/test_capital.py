import numpy as np
import pandas as pd

from bfm.alm.capital import capital_impact

DATE = pd.Timestamp("2021-12-31")


def test_capital_impact():
    shocks = pd.DataFrame(
        {
            "idrssd": [1, 2, 3, 4],
            "report_date": [DATE] * 4,
            "shock_bp": [300] * 4,
            "value_change": [-50.0, -150.0, -10.0, np.nan],
        }
    )
    panel = pd.DataFrame(
        {
            "idrssd": [1, 2, 3, 4],
            "report_date": [DATE] * 4,
            "total_assets": [1000.0] * 4,
            "tier1_capital": [100.0, 100.0, -5.0, 100.0],
        }
    )
    result = capital_impact(shocks, panel).set_index("idrssd")
    assert result.loc[1, "loss_to_tier1"] == 0.5
    assert bool(result.loc[2, "tier1_wiped_out"])
    assert np.isnan(result.loc[3, "loss_to_tier1"])  # negative tier 1: unknown, not a ratio
    assert np.isnan(result.loc[4, "loss_to_tier1"])  # unknown loss stays unknown
    assert pd.isna(result.loc[4, "tier1_wiped_out"])
