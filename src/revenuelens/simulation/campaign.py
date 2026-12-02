"""Retention campaign targeting: historical backtest + hypothetical simulation.

Three kinds of numbers are kept strictly separate:
  * OBSERVED  — what customers actually did in the held-out label window (backtest)
  * PREDICTED — model scores / probabilities
  * SIMULATED — outcomes under user-supplied assumptions (never observed)
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from revenuelens.config import RANDOM_SEED

STRATEGIES = {
    "random": "Random selection (seeded) — the no-information benchmark",
    "recency": "Longest time since last order first — simple business rule",
    "model": "Highest predicted inactivity probability first",
    "value_at_risk": "Highest probability × recent quarterly spend first (prioritises valuable at-risk customers)",
}


@dataclass(frozen=True)
class CampaignAssumptions:
    budget: float = 5000.0                 # GBP available for the campaign
    contact_cost: float = 2.0              # GBP per customer contacted
    offer_cost: float = 15.0               # GBP per redeemed offer
    response_rate: float = 0.10            # share of contacted customers who redeem the offer
    retention_uplift: float = 0.10         # share of would-be-inactive targets kept active by the campaign
    contribution_margin: float = 0.30      # share of revenue kept as contribution
    max_customers: int = 1000              # operational capacity

    def validate(self) -> None:
        for name in ("budget", "contact_cost", "offer_cost", "max_customers"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must be non-negative")
        for name in ("response_rate", "retention_uplift", "contribution_margin"):
            v = getattr(self, name)
            if not 0 <= v <= 1:
                raise ValueError(f"{name} must be between 0 and 1")

    @property
    def expected_cost_per_contact(self) -> float:
        return self.contact_cost + self.response_rate * self.offer_cost


def campaign_size(a: CampaignAssumptions, eligible: int) -> int:
    """Customers that can be contacted: limited by budget, capacity, and eligibility."""
    a.validate()
    cap = min(int(a.max_customers), int(eligible))
    if a.expected_cost_per_contact <= 0:
        return max(cap, 0)
    by_budget = math.floor(a.budget / a.expected_cost_per_contact + 1e-9)
    return max(0, min(cap, by_budget))


def quarterly_value(df: pd.DataFrame) -> pd.Series:
    """Expected 90-day spend if the customer stays active: a quarter of last year's gross spend."""
    return df["gross_365d"].clip(lower=0) / 4.0


def priority_score(df: pd.DataFrame, strategy: str, prob_col: str = "p_inactive",
                   seed: int = RANDOM_SEED) -> np.ndarray:
    if strategy == "random":
        return np.random.default_rng(seed).random(len(df))
    if strategy == "recency":
        return df["recency_days"].to_numpy(dtype=float)
    if strategy == "model":
        return df[prob_col].to_numpy(dtype=float)
    if strategy == "value_at_risk":
        return (df[prob_col] * quarterly_value(df)).to_numpy(dtype=float)
    raise ValueError(f"Unknown strategy '{strategy}'. Choose from {list(STRATEGIES)}")


def select_customers(df: pd.DataFrame, strategy: str, n: int, prob_col: str = "p_inactive",
                     seed: int = RANDOM_SEED) -> pd.DataFrame:
    """Top-n customers by the strategy's priority score (stable, reproducible)."""
    if n <= 0 or df.empty:
        return df.iloc[0:0].copy()
    score = priority_score(df, strategy, prob_col, seed)
    order = np.lexsort((df["customer_id"].astype(str).to_numpy(), -score))  # ties -> customer_id
    return df.iloc[order[: int(n)]].copy().assign(priority=score[order[: int(n)]])


def backtest(test_df: pd.DataFrame, n: int, strategies=tuple(STRATEGIES), prob_col: str = "p_inactive",
             label_col: str = "inactive_90d", seed: int = RANDOM_SEED) -> pd.DataFrame:
    """OBSERVED outcomes of each strategy on the held-out test snapshot."""
    total_inactive = int(test_df[label_col].sum())
    base_rate = float(test_df[label_col].mean()) if len(test_df) else float("nan")
    value = quarterly_value(test_df)
    total_value_inactive = float(value[test_df[label_col] == 1].sum())
    rows = []
    for s in strategies:
        sel = select_customers(test_df, s, n, prob_col, seed)
        hits = int(sel[label_col].sum())
        sel_value_inactive = float(quarterly_value(sel)[sel[label_col] == 1].sum())
        rows.append({
            "strategy": s,
            "selected": len(sel),
            "observed_inactive": hits,
            "precision": hits / len(sel) if len(sel) else float("nan"),
            "recall": hits / total_inactive if total_inactive else float("nan"),
            "lift_vs_base_rate": (hits / len(sel)) / base_rate if len(sel) and base_rate else float("nan"),
            "prior_quarterly_value_of_inactive_selected": sel_value_inactive,
            "share_of_value_at_risk_captured": sel_value_inactive / total_value_inactive if total_value_inactive else float("nan"),
            "observed_future_gross_of_selected": float(sel["future_gross_90d"].sum()) if "future_gross_90d" in sel else float("nan"),
        })
    return pd.DataFrame(rows)


@dataclass
class SimulationResult:
    strategy: str
    customers_contacted: int
    contact_cost: float
    expected_offer_cost: float
    total_expected_cost: float
    expected_redemptions: float
    predicted_inactive_among_targeted: float
    simulated_customers_retained: float
    simulated_revenue_retained: float
    simulated_contribution: float
    simulated_net_value: float
    simulated_roi: float | None

    def as_dict(self) -> dict:
        return asdict(self)


def simulate(current_df: pd.DataFrame, strategy: str, a: CampaignAssumptions,
             prob_col: str = "p_inactive", seed: int = RANDOM_SEED) -> tuple[SimulationResult, pd.DataFrame]:
    """HYPOTHETICAL outcome of a campaign under assumptions `a`.

    customers_contacted          n = min(capacity, eligible, floor(budget / (contact + response × offer)))
    expected cost                n × contact_cost + n × response_rate × offer_cost
    predicted inactive           Σ p_i over targeted customers
    simulated retained           Σ p_i × retention_uplift
    simulated revenue retained   Σ p_i × retention_uplift × quarterly_value_i
    simulated contribution       contribution_margin × simulated revenue retained
    simulated net value          simulated contribution − expected cost
    """
    a.validate()
    n = campaign_size(a, len(current_df))
    sel = select_customers(current_df, strategy, n, prob_col, seed)
    p = sel[prob_col].to_numpy(dtype=float) if len(sel) else np.array([])
    v = quarterly_value(sel).to_numpy(dtype=float) if len(sel) else np.array([])
    contact = len(sel) * a.contact_cost
    redemptions = len(sel) * a.response_rate
    offer = redemptions * a.offer_cost
    cost = contact + offer
    retained = float((p * a.retention_uplift).sum())
    revenue = float((p * a.retention_uplift * v).sum())
    contribution = a.contribution_margin * revenue
    net = contribution - cost
    res = SimulationResult(strategy, len(sel), contact, offer, cost, redemptions, float(p.sum()), retained,
                           revenue, contribution, net, (net / cost) if cost > 0 else None)
    return res, sel


def sensitivity_grid(current_df: pd.DataFrame, strategy: str, a: CampaignAssumptions,
                     uplifts=(0.02, 0.05, 0.10, 0.15, 0.20, 0.30),
                     margins=(0.15, 0.25, 0.35, 0.45), prob_col: str = "p_inactive") -> pd.DataFrame:
    """Simulated net value across retention-uplift × margin assumptions (selection held fixed)."""
    rows = []
    for u in uplifts:
        for m in margins:
            b = CampaignAssumptions(**{**asdict(a), "retention_uplift": u, "contribution_margin": m})
            r, _ = simulate(current_df, strategy, b, prob_col)
            rows.append({"retention_uplift": u, "contribution_margin": m, "net_value": r.simulated_net_value})
    return pd.DataFrame(rows)
