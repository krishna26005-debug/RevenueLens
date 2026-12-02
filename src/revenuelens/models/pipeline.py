"""Model definitions. All preprocessing lives inside sklearn Pipelines, so it is
fitted only on the rows passed to `fit` (the training period) — never on
validation or test rows."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler

from revenuelens.config import RANDOM_SEED
from revenuelens.models.features import FEATURES, LOG_FEATURES, PASSTHROUGH_FEATURES, SIGNED_LOG_FEATURES


def _log1p_nonneg(x):
    return np.log1p(np.clip(x, 0, None))


def _signed_log1p(x):
    return np.sign(x) * np.log1p(np.abs(x))


def make_logistic(C: float = 1.0) -> Pipeline:
    pre = ColumnTransformer(
        [
            ("log", Pipeline([
                ("impute", SimpleImputer(strategy="median", add_indicator=True)),
                ("log", FunctionTransformer(_log1p_nonneg, feature_names_out="one-to-one")),
            ]), LOG_FEATURES),
            ("slog", FunctionTransformer(_signed_log1p, feature_names_out="one-to-one"), SIGNED_LOG_FEATURES),
            ("raw", "passthrough", PASSTHROUGH_FEATURES),
        ],
        verbose_feature_names_out=False,
    )
    return Pipeline([
        ("pre", pre),
        ("scale", StandardScaler()),
        ("clf", LogisticRegression(C=C, max_iter=2000)),
    ])


def make_hgb(learning_rate: float = 0.05, max_leaf_nodes: int = 15, min_samples_leaf: int = 100,
             max_iter: int = 200, l2_regularization: float = 0.0) -> Pipeline:
    # Trees handle NaN natively and are invariant to monotone transforms: no scaling needed.
    return Pipeline([
        ("select", ColumnTransformer([("raw", "passthrough", FEATURES)], verbose_feature_names_out=False)),
        ("clf", HistGradientBoostingClassifier(
            learning_rate=learning_rate, max_leaf_nodes=max_leaf_nodes, min_samples_leaf=min_samples_leaf,
            max_iter=max_iter, l2_regularization=l2_regularization, early_stopping=False,
            random_state=RANDOM_SEED)),
    ])


LOGISTIC_GRID = [{"C": c} for c in (0.0001, 0.0003, 0.001, 0.003, 0.01, 0.03, 0.1, 1.0, 10.0)]
HGB_GRID = [
    {"learning_rate": lr, "max_leaf_nodes": leaves, "min_samples_leaf": msl, "max_iter": it}
    for lr in (0.03, 0.1)
    for leaves in (7, 15)
    for msl in (50, 200)
    for it in (150,)
]
CANDIDATES = {
    "logistic_regression": (make_logistic, LOGISTIC_GRID),
    "gradient_boosting": (make_hgb, HGB_GRID),
}


def recency_baseline_score(df: pd.DataFrame) -> np.ndarray:
    """Business baseline: the longer since the last order, the more likely inactive.
    The score is the raw recency in days (a ranking score, not a probability), so a
    threshold chosen on validation means the same number of days on test."""
    return df["recency_days"].to_numpy(dtype=float)
