"""Application smoke tests: every page renders against the committed artifacts
without exceptions, filters work, empty states render, and no credentials are needed."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "app" / "app.py"
PAGES = ["overview", "retention", "segments", "revenue", "prediction", "campaign", "live", "methodology"]

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

needs_artifacts = pytest.mark.skipif(
    not (ROOT / "artifacts" / "model.joblib").exists() or not (ROOT / "data" / "processed" / "app").exists(),
    reason="committed app artifacts not present",
)


def _run_page(page: str, tmp_path, setup=None) -> AppTest:
    os.environ["REVENUELENS_LIVE_DIR"] = str(tmp_path)   # isolate live-demo stores
    at = AppTest.from_file(str(APP), default_timeout=120)
    at.switch_page(f"views/{page}.py") if page != "overview" else None
    if setup:
        setup(at)
    at.run()
    return at


def _assert_clean(at: AppTest) -> None:
    assert not at.exception, [e.value for e in at.exception]
    errors = [e.value for e in at.error]
    assert not errors, errors


@needs_artifacts
@pytest.mark.parametrize("page", PAGES)
def test_page_renders(page, tmp_path):
    at = _run_page(page, tmp_path)
    _assert_clean(at)
    assert len(at.markdown) > 3


@needs_artifacts
def test_overview_country_filter_and_empty_state(tmp_path):
    at = _run_page("overview", tmp_path)
    at.multiselect(key="w_countries").select("Germany").run()
    _assert_clean(at)
    assert "Germany" in at.session_state["f_countries"]
    # narrow to a period+country with no orders -> friendly empty state, no crash
    at.session_state["f_range"] = (at.session_state["f_range"][0],) * 2
    at.multiselect(key="w_countries").unselect("Germany").select("Bahrain").run()
    _assert_clean(at)


@needs_artifacts
def test_campaign_zero_budget_is_handled(tmp_path):
    at = _run_page("campaign", tmp_path)
    at.number_input[0].set_value(0.0)
    at.button[0].click().run()   # form submit
    _assert_clean(at)


@needs_artifacts
def test_live_replay_updates_dashboard(tmp_path):
    at = _run_page("live", tmp_path)
    _assert_clean(at)
    at.button[0].click().run()   # Start replay
    _assert_clean(at)
    stream = at.query_params["stream"]
    from revenuelens.live.paths import stream_path
    from revenuelens.live.store import LiveStore
    state = LiveStore(stream_path(stream[0] if isinstance(stream, list) else stream)).get_state()
    assert state["replay_status"] == "running"


def test_no_secrets_required():
    """The public demo must not depend on secrets."""
    assert not (ROOT / ".streamlit" / "secrets.toml").exists()
    for f in (ROOT / "app").rglob("*.py"):
        assert "st.secrets[" not in f.read_text(encoding="utf-8"), f
