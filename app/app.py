"""RevenueLens — Streamlit entry point.

Run locally:  streamlit run app/app.py
"""
from __future__ import annotations

import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent
for p in (str(ROOT / "src"), str(APP_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import streamlit as st  # noqa: E402

st.set_page_config(page_title="RevenueLens · Customer Retention & Revenue", page_icon="📊", layout="wide",
                   initial_sidebar_state="expanded")

from components import data, theme  # noqa: E402

theme.register_plotly_template()
theme.inject_css()

missing = data.missing_files()
if missing:
    st.error("RevenueLens could not find its pre-computed data, so the dashboard cannot load.")
    st.markdown("Missing files:\n" + "\n".join(f"- `{m}`" for m in missing))
    st.markdown("Rebuild them locally with `python scripts/run_pipeline.py` (see README).")
    st.stop()

PAGES = APP_DIR / "views"
nav = st.navigation({
    "Analyse": [
        st.Page(PAGES / "overview.py", title="Executive Overview", icon=":material/space_dashboard:", default=True),
        st.Page(PAGES / "retention.py", url_path="retention", title="Customer Retention", icon=":material/grid_on:"),
        st.Page(PAGES / "segments.py", url_path="segments", title="Customer Segments", icon=":material/group:"),
        st.Page(PAGES / "revenue.py", url_path="revenue", title="Revenue Drivers", icon=":material/bar_chart:"),
    ],
    "Decide": [
        st.Page(PAGES / "prediction.py", url_path="prediction", title="Inactivity Prediction", icon=":material/insights:"),
        st.Page(PAGES / "campaign.py", url_path="campaign", title="Campaign Simulator", icon=":material/campaign:"),
    ],
    "Live demo": [
        st.Page(PAGES / "live.py", url_path="live", title="Live Event Replay", icon=":material/sensors:"),
    ],
    "About": [
        st.Page(PAGES / "methodology.py", url_path="methodology", title="Methodology & Data Quality", icon=":material/fact_check:"),
    ],
})

st.logo(str(APP_DIR / "assets" / "logo.svg"), icon_image=str(APP_DIR / "assets" / "icon.svg"), size="large")
with st.sidebar:
    st.markdown(
        '<div class="rl-side-card"><div class="t">Dataset at a glance</div>'
        '<div class="rl-side-stat"><span class="k">Source</span><span class="v">UCI Online Retail II</span></div>'
        '<div class="rl-side-stat"><span class="k">Period</span><span class="v">Dec 2009 – Dec 2011</span></div>'
        '<div class="rl-side-stat"><span class="k">Transactions</span><span class="v">1.04M lines</span></div>'
        '<div class="rl-side-stat"><span class="k">Customers</span><span class="v">5,852</span></div>'
        '<div class="rl-side-stat"><span class="k">Countries</span><span class="v">43</span></div></div>'
        '<div class="rl-side-note">Historical data, not live. <i>Decide</i> pages use a model and stated '
        "assumptions; <i>Live demo</i> replays 2011 events.</div>",
        unsafe_allow_html=True,
    )

try:
    nav.run()
except Exception:  # noqa: BLE001 - never show stack traces to public visitors
    import logging
    logging.getLogger("revenuelens.app").exception("Page failed to render")
    st.error("Something went wrong while rendering this page. Please try another page or reload. "
             "The error has been logged.")
