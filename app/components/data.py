"""Cached access to the pre-computed data and model artifacts.

Nothing here trains or rebuilds anything: the app only reads files produced by
the pipeline, so a cold start is fast and identical for every visitor.
"""
from __future__ import annotations

import json
from pathlib import Path

import joblib
import pandas as pd
import streamlit as st

from revenuelens.analytics import queries as q
from revenuelens.config import APP_DATA_DIR, ARTIFACTS_DIR, REPORTS_DIR

REQUIRED_ARTIFACTS = ["model.joblib", "model_metadata.json", "evaluation.json", "feature_importance.json",
                      "predictions_test.parquet", "predictions_current.parquet", "campaign_backtest.json"]
REQUIRED_REPORTS = ["data_quality.json", "reconciliation_checks.json"]


def missing_files() -> list[str]:
    out = [f"data/processed/app/{t}.parquet" for t in q.APP_TABLES if not (APP_DATA_DIR / f"{t}.parquet").exists()]
    out += [f"artifacts/{a}" for a in REQUIRED_ARTIFACTS if not (ARTIFACTS_DIR / a).exists()]
    out += [f"reports/{r}" for r in REQUIRED_REPORTS if not (REPORTS_DIR / r).exists()]
    return out


@st.cache_resource(show_spinner="Loading analytical tables…")
def db():
    return q.connect()


@st.cache_data(show_spinner=False)
def bounds() -> dict:
    return q.data_bounds(db().cursor())


@st.cache_data(show_spinner=False)
def read_json(name: str, folder: str = "artifacts") -> dict:
    base = ARTIFACTS_DIR if folder == "artifacts" else REPORTS_DIR
    return json.loads(Path(base / name).read_text(encoding="utf-8"))


@st.cache_data(show_spinner=False)
def read_parquet(name: str) -> pd.DataFrame:
    return pd.read_parquet(ARTIFACTS_DIR / name)


@st.cache_resource(show_spinner=False)
def model():
    return joblib.load(ARTIFACTS_DIR / "model.joblib")


@st.cache_data(show_spinner=False, max_entries=64)
def cached_query(fn_name: str, filters: q.Filters, **kwargs):
    """Cache filter-dependent queries (Filters is hashable)."""
    # DuckDB connections are not thread-safe; each query gets its own cursor.
    return getattr(q, fn_name)(db().cursor(), filters, **kwargs)
