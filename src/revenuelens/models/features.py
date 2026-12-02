"""Feature definitions and the chronological split for the inactivity model."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

from revenuelens.config import HORIZON_DAYS

# name -> plain-English definition (all computed from data strictly before the cutoff)
FEATURE_DEFINITIONS: dict[str, str] = {
    "recency_days": "Days from the last order to the cutoff date",
    "tenure_days": "Days from the first observed order to the cutoff date",
    "orders_total": "Number of orders before the cutoff",
    "orders_30d": "Orders in the 30 days before the cutoff",
    "orders_90d": "Orders in the 90 days before the cutoff",
    "orders_prev_90d": "Orders 91-180 days before the cutoff",
    "orders_365d": "Orders in the 365 days before the cutoff",
    "orders_90d_change": "orders_90d minus orders_prev_90d (momentum)",
    "gross_total": "Gross merchandise spend before the cutoff (GBP)",
    "gross_90d": "Gross spend in the 90 days before the cutoff (GBP)",
    "gross_365d": "Gross spend in the 365 days before the cutoff (GBP)",
    "net_total": "Gross spend minus returns before the cutoff (GBP)",
    "avg_order_value": "Average gross value per order (GBP)",
    "avg_days_between_orders": "Average gap between orders (missing for one-order customers)",
    "days_between_last_two": "Gap between the two most recent orders (missing for one-order customers)",
    "avg_products_per_order": "Average distinct products per order",
    "active_months_total": "Number of distinct calendar months with an order",
    "return_ratio_365d": "Returned value / gross spend over the last 365 days",
    "is_uk": "1 if the customer's main country is the United Kingdom",
}
FEATURES = list(FEATURE_DEFINITIONS)
LOG_FEATURES = [
    "recency_days", "tenure_days", "orders_total", "orders_30d", "orders_90d", "orders_prev_90d",
    "orders_365d", "gross_total", "gross_90d", "gross_365d", "avg_order_value",
    "avg_days_between_orders", "days_between_last_two", "avg_products_per_order", "active_months_total",
]
SIGNED_LOG_FEATURES = ["net_total", "orders_90d_change"]
PASSTHROUGH_FEATURES = ["return_ratio_365d", "is_uk"]
assert set(LOG_FEATURES + SIGNED_LOG_FEATURES + PASSTHROUGH_FEATURES) == set(FEATURES)

TARGET = "inactive_90d"
OUTCOME_COLUMNS = ["inactive_90d", "future_gross_90d", "label_observable"]  # never features


@dataclass(frozen=True)
class Split:
    train: list[date]
    validation: list[date]
    test: date
    horizon_days: int

    def as_dict(self) -> dict:
        return {"train": [d.isoformat() for d in self.train],
                "validation": [d.isoformat() for d in self.validation],
                "test": self.test.isoformat(), "horizon_days": self.horizon_days}


def chronological_split(labelled_cutoffs: list[date], horizon: int = HORIZON_DAYS, n_val: int = 4) -> Split:
    """Test = latest labelled cutoff. Validation = the n_val latest cutoffs whose label
    window closes on/before the test cutoff. Train = cutoffs whose label window closes
    on/before the first validation cutoff. No label window overlaps the next period."""
    cutoffs = sorted(set(labelled_cutoffs))
    if len(cutoffs) < 3:
        raise ValueError("Need at least three labelled cutoffs for a train/validation/test split")
    test = cutoffs[-1]
    gap = timedelta(days=horizon)
    val_pool = [c for c in cutoffs if c + gap <= test]
    validation = val_pool[-n_val:]
    if not validation:
        raise ValueError("No validation cutoff has a label window that closes before the test cutoff")
    train = [c for c in cutoffs if c + gap <= validation[0]]
    if not train:
        raise ValueError("No training cutoff has a label window that closes before validation starts")
    return Split(train, validation, test, horizon)


def coerce_features(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with feature columns as float64 (NaN for missing).
    DuckDB returns nullable Int64 columns that scikit-learn cannot consume."""
    missing = [f for f in FEATURES if f not in df.columns]
    if missing:
        raise KeyError(f"Missing feature columns: {missing}")
    out = df.copy()
    out[FEATURES] = out[FEATURES].astype("float64")
    return out


def to_date_series(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s).dt.date
