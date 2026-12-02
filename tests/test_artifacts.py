"""Consistency checks on the committed artifacts produced from the REAL dataset.
(Skipped if artifacts are absent.) These guard against stale or mismatched outputs."""
import json
from pathlib import Path

import joblib
import pandas as pd
import pytest

from revenuelens.models.features import FEATURES

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "artifacts"
APP = ROOT / "data" / "processed" / "app"
pytestmark = pytest.mark.skipif(not (ART / "model.joblib").exists(), reason="artifacts not built")


def load(name):
    return json.loads((ART / name).read_text(encoding="utf-8"))


def test_metadata_matches_evaluation_and_predictions():
    meta, ev = load("model_metadata.json"), load("evaluation.json")
    assert meta["selected_model"] == ev["selected_model"] == ev["validation"]["selected_model"]
    test = pd.read_parquet(ART / "predictions_test.parquet")
    assert len(test) == meta["rows"]["test"] == ev["test"]["metrics"]["recency_baseline"]["n"]
    assert pd.to_datetime(test.cutoff).dt.date.astype(str).unique().tolist() == [meta["split"]["test"]]
    assert test.inactive_90d.notna().all()
    cur = pd.read_parquet(ART / "predictions_current.parquet")
    assert len(cur) == meta["scoring_rows"] and cur.p_inactive.between(0, 1).all()
    assert cur.customer_id.is_unique


def test_split_dates_are_ordered_with_gaps():
    sp = load("model_metadata.json")["split"]
    h = pd.Timedelta(days=sp["horizon_days"])
    assert pd.Timestamp(sp["train"][-1]) + h <= pd.Timestamp(sp["validation"][0])
    assert pd.Timestamp(sp["validation"][-1]) + h <= pd.Timestamp(sp["test"])


def test_saved_model_reproduces_saved_test_scores():
    meta = load("model_metadata.json")
    model = joblib.load(ART / "model.joblib")
    test = pd.read_parquet(ART / "predictions_test.parquet")
    p = model.predict_proba(test[FEATURES].astype(float))[:, 1]
    assert abs(p - test[f"score_{meta['selected_model']}"].to_numpy()).max() < 1e-9


def test_reported_metrics_are_test_period_values():
    ev = load("evaluation.json")
    for m, r in ev["test"]["metrics"].items():
        assert 0 <= r["average_precision"] <= 1 and 0 <= r["roc_auc"] <= 1
    assert set(ev["test"]["metrics"]) == {"recency_baseline", "logistic_regression", "gradient_boosting"}


def test_app_tables_reconcile_with_quality_report():
    dq = json.loads((ROOT / "reports" / "data_quality.json").read_text(encoding="utf-8"))
    o = pd.read_parquet(APP / "fct_orders.parquet")
    r = pd.read_parquet(APP / "fct_returns.parquet")
    assert len(o) == dq["unique_sale_invoices"]
    assert o.gross_value.sum() == pytest.approx(dq["revenue"]["gross_sales"], abs=1.0)
    assert r.return_value.sum() == pytest.approx(dq["revenue"]["returns"], abs=1.0)
    d = pd.read_parquet(APP / "dim_customers.parquet")
    assert len(d) == dq["unique_customers_with_sale"]


def test_backtest_artifact_consistent():
    bt = load("campaign_backtest.json")
    test = pd.read_parquet(ART / "predictions_test.parquet")
    assert bt["population"] == len(test) and bt["observed_inactive"] == int(test.inactive_90d.sum())


def test_reconciliation_checks_all_passed():
    rc = json.loads((ROOT / "reports" / "reconciliation_checks.json").read_text(encoding="utf-8"))
    assert all(c["passed"] for c in rc["checks"])


def test_replay_feed_is_pseudonymised():
    feed = pd.read_parquet(ROOT / "data" / "replay" / "replay_events.parquet")
    ids = set(pd.read_parquet(APP / "dim_customers.parquet").customer_id)
    assert not set(feed.customer_ref) & ids
    assert feed.event_id.is_unique and feed.seq.is_monotonic_increasing
    assert not feed.event_id.str.contains(r"replay-\d{6}$").any()       # not raw invoice numbers
