"""Model pipeline tests: split logic, leakage guards, artifacts (synthetic snapshots)."""
from datetime import date, timedelta

import joblib
import numpy as np
import pandas as pd
import pytest

from conftest import synthetic_snapshots
from revenuelens.models import train as train_mod
from revenuelens.models.evaluate import precision_recall_at_k, top_k_mask
from revenuelens.models.explain import local_explanation
from revenuelens.models.features import FEATURES, TARGET, chronological_split, coerce_features
from revenuelens.models.pipeline import make_logistic, recency_baseline_score


def months(a, b):
    out, d = [], a
    while d <= b:
        out.append(d)
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return out


def test_chronological_split_has_no_overlapping_label_windows():
    cut = months(date(2010, 3, 1), date(2011, 9, 1))
    s = chronological_split(cut, horizon=90, n_val=4)
    gap = timedelta(days=90)
    assert s.test == date(2011, 9, 1)
    assert max(s.validation) + gap <= s.test
    assert max(s.train) + gap <= min(s.validation)
    assert max(s.train) < min(s.validation) < s.test
    assert not set(s.train) & set(s.validation)


def test_split_requires_enough_cutoffs():
    with pytest.raises(ValueError):
        chronological_split([date(2011, 1, 1), date(2011, 2, 1)], horizon=90)
    with pytest.raises(ValueError):
        chronological_split([date(2011, 1, 1), date(2011, 2, 1), date(2011, 3, 1)], horizon=90)


def test_coerce_features_handles_nullable_ints():
    df = pd.DataFrame({f: pd.array([1, None], dtype="Int64") for f in FEATURES})
    out = coerce_features(df)
    assert (out[FEATURES].dtypes == "float64").all()
    assert np.isnan(out.loc[1, FEATURES[0]])
    with pytest.raises(KeyError):
        coerce_features(df.drop(columns=[FEATURES[0]]))


def test_preprocessing_fitted_on_training_rows_only():
    snaps = coerce_features(synthetic_snapshots())
    tr = snaps[snaps.cutoff < "2011-01-01"]
    other = snaps[snaps.cutoff >= "2011-01-01"].copy()
    other["gross_total"] = other["gross_total"] * 1000           # wildly different scale
    m = make_logistic().fit(tr[FEATURES], tr[TARGET].astype(int))
    scaler_mean_before = m.named_steps["scale"].mean_.copy()
    m.predict_proba(other[FEATURES])                               # predicting must not refit
    np.testing.assert_array_equal(scaler_mean_before, m.named_steps["scale"].mean_)


def test_training_uses_validation_not_test_for_selection(monkeypatch):
    snaps = synthetic_snapshots()
    seen = []
    real = train_mod.average_precision_score

    def spy(y, s):
        seen.append(len(y))
        return real(y, s)

    monkeypatch.setattr(train_mod, "average_precision_score", spy)
    res = train_mod.run_training(snaps, n_val=2)
    n_val, n_test = len(res.frames["validation"]), len(res.frames["test"])
    assert seen and all(n == n_val for n in seen)                  # every selection score is on validation
    assert n_val != n_test
    assert res.selected in ("logistic_regression", "gradient_boosting")
    test_cut = pd.to_datetime(res.frames["test"].cutoff).dt.date.unique()
    assert list(test_cut) == [res.split.test]
    assert res.frames["test"][TARGET].notna().all()               # no unlabeled rows in evaluation
    assert pd.to_datetime(res.frames["train"].cutoff).max().date() + timedelta(days=90) <= min(res.split.validation)


def test_model_beats_random_on_learnable_synthetic_signal():
    res = train_mod.run_training(synthetic_snapshots(n_customers=80), n_val=2)
    m = res.test["metrics"][res.selected]
    assert m["roc_auc"] > 0.7                                     # label was generated from recency


def test_saved_model_loads_and_predicts(tmp_path):
    snaps = coerce_features(synthetic_snapshots())
    lab = snaps[snaps[TARGET].notna()]
    m = make_logistic().fit(lab[FEATURES], lab[TARGET].astype(int))
    joblib.dump(m, tmp_path / "m.joblib")
    loaded = joblib.load(tmp_path / "m.joblib")
    p = loaded.predict_proba(lab[FEATURES].head(7))
    assert p.shape == (7, 2) and np.allclose(p.sum(axis=1), 1)
    assert loaded.predict_proba(lab[FEATURES].head(1)).shape == (1, 2)   # single row works
    with pytest.raises(ValueError):
        loaded.predict_proba(lab[FEATURES].head(0))                       # empty input -> clear error


def test_local_explanation_shape_and_direction():
    snaps = coerce_features(synthetic_snapshots())
    lab = snaps[snaps[TARGET].notna()]
    m = make_logistic().fit(lab[FEATURES], lab[TARGET].astype(int))
    ref = lab[FEATURES].median()
    row = lab[FEATURES].head(1).copy()
    row["recency_days"] = 360.0
    e = local_explanation(m, row, ref)
    assert len(e) == len(FEATURES)
    assert e.set_index("feature").loc["recency_days", "effect_on_probability"] > 0
    with pytest.raises(ValueError):
        local_explanation(m, lab[FEATURES].head(2), ref)


def test_capacity_metrics():
    y = np.array([1, 0, 1, 0, 1])
    s = np.array([0.9, 0.8, 0.7, 0.1, 0.05])
    assert top_k_mask(s, 2).tolist() == [True, True, False, False, False]
    p, r = precision_recall_at_k(y, s, 2)
    assert p == 0.5 and r == pytest.approx(1 / 3)
    assert top_k_mask(s, 0).sum() == 0 and top_k_mask(s, 99).sum() == 5


def test_recency_baseline_is_raw_days():
    df = pd.DataFrame({"recency_days": [10, 200, 50]})
    assert recency_baseline_score(df).tolist() == [10.0, 200.0, 50.0]
