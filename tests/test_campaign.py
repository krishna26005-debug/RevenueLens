"""Campaign targeting / simulation tests (SYNTHETIC customer tables)."""
import numpy as np
import pandas as pd
import pytest

from revenuelens.simulation.campaign import (CampaignAssumptions, backtest, campaign_size, select_customers,
                                             sensitivity_grid, simulate)


@pytest.fixture()
def customers():
    """SYNTHETIC: 10 customers with probabilities, recency, spend, and observed outcome."""
    return pd.DataFrame({
        "customer_id": [str(i) for i in range(10)],
        "p_inactive": [0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1, 0.05],
        "recency_days": [300, 10, 200, 50, 120, 5, 90, 40, 30, 20],
        "gross_365d": [40, 4000, 400, 800, 100, 2000, 60, 1000, 500, 300],
        "inactive_90d": [1, 0, 1, 1, 0, 0, 1, 0, 0, 0],
        "future_gross_90d": [0, 900, 0, 0, 30, 500, 0, 250, 100, 80],
    })


def test_budget_limits_selection():
    a = CampaignAssumptions(budget=100, contact_cost=2, offer_cost=10, response_rate=0.3, max_customers=1000)
    assert a.expected_cost_per_contact == pytest.approx(5.0)
    assert campaign_size(a, eligible=10_000) == 20
    assert campaign_size(a, eligible=7) == 7                      # eligibility cap
    a2 = CampaignAssumptions(budget=10_000, contact_cost=1, offer_cost=0, response_rate=0, max_customers=50)
    assert campaign_size(a2, eligible=10_000) == 50               # capacity cap


def test_zero_cost_and_zero_budget_boundaries():
    free = CampaignAssumptions(budget=0, contact_cost=0, offer_cost=0, response_rate=0.5, max_customers=30)
    assert campaign_size(free, 100) == 30
    broke = CampaignAssumptions(budget=0, contact_cost=1, max_customers=30)
    assert campaign_size(broke, 100) == 0


def test_invalid_assumptions_rejected():
    with pytest.raises(ValueError):
        campaign_size(CampaignAssumptions(response_rate=1.5), 10)
    with pytest.raises(ValueError):
        campaign_size(CampaignAssumptions(budget=-1), 10)


def test_strategies_select_expected_customers(customers):
    assert select_customers(customers, "model", 3).customer_id.tolist() == ["0", "1", "2"]
    assert select_customers(customers, "recency", 2).customer_id.tolist() == ["0", "2"]
    var = select_customers(customers, "value_at_risk", 1)
    assert var.customer_id.tolist() == ["1"]                     # 0.8 * 4000/4 is the largest
    with pytest.raises(ValueError):
        select_customers(customers, "astrology", 2)


def test_random_selection_is_reproducible(customers):
    a = select_customers(customers, "random", 5, seed=7).customer_id.tolist()
    b = select_customers(customers, "random", 5, seed=7).customer_id.tolist()
    assert a == b and len(set(a)) == 5


def test_empty_selection(customers):
    assert select_customers(customers, "model", 0).empty
    assert select_customers(customers.iloc[0:0], "model", 5).empty
    res, sel = simulate(customers, "model", CampaignAssumptions(budget=0, contact_cost=5))
    assert res.customers_contacted == 0 and sel.empty
    assert res.total_expected_cost == 0 and res.simulated_roi is None


def test_backtest_reports_observed_outcomes(customers):
    bt = backtest(customers, 3).set_index("strategy")
    assert bt.loc["model", "observed_inactive"] == 2              # customers 0, 2 inactive; 1 active
    assert bt.loc["model", "precision"] == pytest.approx(2 / 3)
    assert bt.loc["model", "recall"] == pytest.approx(2 / 4)
    assert bt.loc["recency", "observed_inactive"] == 2            # recency 300, 200, 120 -> ids 0, 2, 4 -> 1, 1, 0
    assert set(bt.columns) >= {"selected", "observed_inactive", "precision", "recall"}
    assert not any("simulated" in c for c in bt.columns)         # backtest never mixes in simulated values


def test_simulation_cost_formula(customers):
    a = CampaignAssumptions(budget=1000, contact_cost=2, offer_cost=10, response_rate=0.2,
                            retention_uplift=0.5, contribution_margin=0.4, max_customers=3)
    res, sel = simulate(customers, "model", a)
    assert res.customers_contacted == 3
    assert res.contact_cost == pytest.approx(6.0)
    assert res.expected_offer_cost == pytest.approx(3 * 0.2 * 10)
    p = np.array([0.9, 0.8, 0.7])
    v = np.array([40, 4000, 400]) / 4
    assert res.simulated_customers_retained == pytest.approx((p * 0.5).sum())
    assert res.simulated_revenue_retained == pytest.approx((p * 0.5 * v).sum())
    assert res.simulated_net_value == pytest.approx(0.4 * (p * 0.5 * v).sum() - 12.0)
    assert all(k.startswith(("simulated", "customers", "contact", "expected", "total", "predicted", "strategy"))
               for k in res.as_dict())


def test_sensitivity_grid_monotone_in_uplift(customers):
    g = sensitivity_grid(customers, "model", CampaignAssumptions(max_customers=5))
    for m, grp in g.groupby("contribution_margin"):
        assert grp.sort_values("retention_uplift").net_value.is_monotonic_increasing
