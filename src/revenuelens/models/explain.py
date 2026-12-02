"""Model explanations.

* Global: permutation importance (drop in average precision when a feature is
  shuffled) on the validation period, plus standardised logistic coefficients.
* Local: "reference substitution" — for one customer, replace each feature with
  its training-median reference value and record how the predicted probability
  changes. Model-agnostic, cheap, and honest about what it measures: sensitivity
  of this model's score, NOT a causal effect.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.inspection import permutation_importance

from revenuelens.config import RANDOM_SEED
from revenuelens.models.features import FEATURES


def global_permutation_importance(model, X: pd.DataFrame, y: np.ndarray, n_repeats: int = 5) -> pd.DataFrame:
    res = permutation_importance(model, X[FEATURES], y, scoring="average_precision",
                                 n_repeats=n_repeats, random_state=RANDOM_SEED, n_jobs=1)
    return (pd.DataFrame({"feature": FEATURES, "importance_mean": res.importances_mean,
                          "importance_std": res.importances_std})
            .sort_values("importance_mean", ascending=False, ignore_index=True))


def logistic_coefficients(pipeline) -> pd.DataFrame:
    names = pipeline.named_steps["pre"].get_feature_names_out()
    coefs = pipeline.named_steps["clf"].coef_.ravel()
    return (pd.DataFrame({"feature": names, "coefficient": coefs})
            .assign(abs_coef=lambda d: d.coefficient.abs())
            .sort_values("abs_coef", ascending=False, ignore_index=True)
            .drop(columns="abs_coef"))


def local_explanation(model, row: pd.DataFrame, reference: pd.Series) -> pd.DataFrame:
    """row: single-row frame with FEATURES. reference: per-feature reference values.
    Returns per-feature change in predicted probability when the customer's value
    is used instead of the reference (positive = pushes towards 'inactive')."""
    if len(row) != 1:
        raise ValueError("local_explanation expects exactly one row")
    base = row[FEATURES].copy()
    p_actual = float(model.predict_proba(base)[0, 1])
    variants = pd.concat([base] * len(FEATURES), ignore_index=True)
    for i, f in enumerate(FEATURES):
        variants.loc[i, f] = reference[f]
    p_ref = model.predict_proba(variants)[:, 1]
    return (pd.DataFrame({
        "feature": FEATURES,
        "customer_value": base.iloc[0].to_numpy(),
        "reference_value": [reference[f] for f in FEATURES],
        "effect_on_probability": p_actual - p_ref,
    })
        .assign(abs_effect=lambda d: d.effect_on_probability.abs())
        .sort_values("abs_effect", ascending=False, ignore_index=True)
        .drop(columns="abs_effect"))
