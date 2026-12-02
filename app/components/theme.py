"""Visual system: palette, Plotly template, icons and page CSS.

Colours follow a pre-validated reference palette (categorical slots in fixed
order, one-hue sequential ramp, blue<->red diverging with a grey midpoint,
reserved status colours always paired with a text label).
"""
from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

# Categorical slots - assign in this order, never cycle.
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
BLUE, ORANGE, AQUA = SERIES[0], SERIES[1], SERIES[2]
SEQUENTIAL = ["#f4f8fe", "#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]
DIVERGING = [[0.0, "#c0392b"], [0.25, "#ec8a8a"], [0.5, "#efefef"], [0.75, "#84b9f3"], [1.0, "#1757ac"]]
STATUS = {"good": "#0aac23", "warning": "#fbb315", "serious": "#f18a59", "critical": "#dc3c3d"}

INK = "#191919"
INK_2 = "#666666"
GRID = "#eceef2"
AXIS = "#c2c2c2"
SURFACE = "#ffffff"
PAGE = "#f4f6fa"                      # page canvas behind the cards
NAVY = "#0e2a47"
CARD_BORDER = "rgba(16,24,40,0.08)"
SHADOW = "0 1px 3px rgba(16,24,40,0.06), 0 1px 2px rgba(16,24,40,0.04)"
MUTED_FILL = "#c9d6e6"                # de-emphasised marks (e.g. partial month)

FONT = "Inter, 'Segoe UI', system-ui, -apple-system, sans-serif"

# Stable colour per RFM segment (colour follows the entity, not its rank).
SEGMENT_COLORS = {
    "Champions": SERIES[0], "Loyal Customers": SERIES[2], "Promising": SERIES[6], "New Customers": SERIES[4],
    "Cannot Lose Them": SERIES[1], "At Risk": SERIES[3], "Hibernating": "#8c8c8c", "Lost": "#b5b5b5",
}
METHOD_COLORS = {"recency_baseline": "#8c8c8c", "logistic_regression": SERIES[0], "gradient_boosting": SERIES[1],
                 "random": "#b5b5b5", "recency": "#8c8c8c", "model": SERIES[0], "value_at_risk": SERIES[2]}

# Small line icons (24x24, stroke = currentColor) used in KPI cards.
_ICON_PATHS = {
    "revenue": '<path d="M16 6.5A4 4 0 0 0 9 9v9"/><path d="M6 13h7"/><path d="M6 18h12"/>',
    "orders": '<circle cx="9" cy="20" r="1.3"/><circle cx="18" cy="20" r="1.3"/>'
              '<path d="M3 4h2.5l2.2 11h10.6l2-8H6.6"/>',
    "customers": '<circle cx="9" cy="8" r="3.2"/><path d="M3.5 19c.6-3 2.9-5 5.5-5s4.9 2 5.5 5"/>'
                 '<path d="M16 5.2a3 3 0 0 1 0 5.6"/><path d="M17.5 14.3c1.6.7 2.7 2.4 3 4.7"/>',
    "repeat": '<path d="M4 11a8 8 0 0 1 13.7-5.7L20 7.5"/><path d="M20 3.5v4h-4"/>'
              '<path d="M20 13a8 8 0 0 1-13.7 5.7L4 16.5"/><path d="M4 20.5v-4h4"/>',
    "returns": '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
    "target": '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><circle cx="12" cy="12" r="1"/>',
    "chart": '<path d="M4 20V10"/><path d="M10 20V4"/><path d="M16 20v-7"/><path d="M22 20H2"/>',
    "shield": '<path d="M12 3 4.5 6v5.5c0 4.6 3.2 8 7.5 9.5 4.3-1.5 7.5-4.9 7.5-9.5V6z"/><path d="m9 12 2 2 4-4"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "bolt": '<path d="M13 3 5 13.5h6L10 21l8-10.5h-6z"/>',
    "coins": '<ellipse cx="9" cy="7" rx="5.5" ry="2.5"/><path d="M3.5 7v4c0 1.4 2.5 2.5 5.5 2.5s5.5-1.1 5.5-2.5V7"/>'
             '<path d="M9.5 16.5c.6 1.2 2.8 2 5 2 3 0 5.5-1.1 5.5-2.5v-4c0-1.2-1.8-2.2-4.3-2.4"/>',
    "users": '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c.8-3.6 3.6-6 7-6s6.2 2.4 7 6"/>',
}
ICON_TINTS = {  # (icon colour, tile background)
    "blue": (BLUE, "#eaf3fd"), "aqua": ("#00876c", "#e3f7f1"), "violet": ("#5a3fd0", "#efebfd"),
    "orange": ("#c4561c", "#fdeee5"), "amber": ("#9a6a00", "#fff4d6"), "slate": ("#475569", "#eef1f5"),
}


def icon_svg(name: str) -> str:
    path = _ICON_PATHS.get(name, _ICON_PATHS["chart"])
    return ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
            f'stroke-linecap="round" stroke-linejoin="round">{path}</svg>')


def register_plotly_template() -> None:
    t = go.layout.Template()
    t.layout = go.Layout(
        font=dict(family=FONT, size=13, color=INK),
        paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        colorway=SERIES,
        margin=dict(l=18, r=18, t=58, b=16),
        title=dict(font=dict(size=15, color=INK), x=0.02, xanchor="left", y=0.97, yanchor="top"),
        xaxis=dict(showgrid=False, linecolor=AXIS, ticks="outside", tickcolor=AXIS,
                   tickfont=dict(color=INK_2, size=12), title=dict(font=dict(color=INK_2, size=12))),
        yaxis=dict(gridcolor=GRID, zeroline=False, linecolor="rgba(0,0,0,0)", tickfont=dict(color=INK_2, size=12),
                   title=dict(font=dict(color=INK_2, size=12))),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, xanchor="right", x=0.99,
                    font=dict(color=INK_2, size=12), bgcolor="rgba(0,0,0,0)"),
        hoverlabel=dict(bgcolor="white", bordercolor=AXIS, font=dict(family=FONT, color=INK, size=12)),
        bargap=0.25,
    )
    pio.templates["revenuelens"] = t
    pio.templates.default = "revenuelens"


CSS = f"""
<style>
  /* ---------- page canvas ---------- */
  [data-testid="stAppViewContainer"], [data-testid="stMain"] {{ background: {PAGE}; }}
  [data-testid="stHeader"] {{ background: rgba(244,246,250,0.85); backdrop-filter: blur(6px); }}
  .block-container {{ padding-top: 4.2rem; padding-bottom: 3rem; max-width: 1320px; }}
  h1, h2, h3 {{ letter-spacing: -0.01em; color: {INK}; }}

  /* ---------- sidebar ---------- */
  [data-testid="stSidebar"] {{ background: linear-gradient(180deg, {NAVY} 0%, #10263f 100%); border-right: none; }}
  [data-testid="stSidebar"] p, [data-testid="stSidebar"] span, [data-testid="stSidebar"] div {{ color: #c9d6e6; }}
  [data-testid="stNavSectionHeader"], [data-testid="stNavSectionHeader"] * {{
      color: #7f93ad !important; font-size: 0.72rem !important; letter-spacing: 0.09em;
      text-transform: uppercase; font-weight: 650 !important; }}
  [data-testid="stSidebarNavLink"] {{ border-radius: 8px; margin: 1px 0; }}
  [data-testid="stSidebarNavLink"]:hover {{ background: rgba(255,255,255,0.07); }}
  [data-testid="stSidebarNavLink"] span {{ color: #d5e0ee !important; }}
  [data-testid="stSidebarNavLink"][aria-current="page"] {{ background: rgba(37,125,224,0.30);
      box-shadow: inset 3px 0 0 #6fb1f7; }}
  [data-testid="stSidebarNavLink"][aria-current="page"] span {{ color: #ffffff !important; font-weight: 650; }}
  .rl-side-card {{ background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.09);
                   border-radius: 10px; padding: 0.75rem 0.85rem; font-size: 0.8rem; line-height: 1.45; }}
  .rl-side-card .t {{ color: #ffffff; font-weight: 650; margin-bottom: 0.35rem; }}
  .rl-side-stat {{ display: flex; justify-content: space-between; padding: 0.16rem 0;
                   border-bottom: 1px dashed rgba(255,255,255,0.08); }}
  .rl-side-stat:last-child {{ border-bottom: none; }}
  .rl-side-stat .k {{ color: #9fb2c9; }}
  .rl-side-stat .v {{ color: #ffffff; font-weight: 600; font-variant-numeric: tabular-nums; }}
  .rl-side-note {{ color: #8ea3bd; font-size: 0.74rem; margin-top: 0.7rem; line-height: 1.5; }}

  /* ---------- cards: charts, tables, expanders, forms ---------- */
  [data-testid="stPlotlyChart"] {{ background: {SURFACE}; border-radius: 12px; padding: 0; overflow: hidden;
      border: 1px solid {CARD_BORDER}; box-shadow: {SHADOW}; }}
  [data-testid="stDataFrame"] {{ border-radius: 12px; box-shadow: {SHADOW}; background: {SURFACE}; }}
  [data-testid="stExpander"] details {{ background: {SURFACE}; border-radius: 12px !important;
      border: 1px solid {CARD_BORDER} !important; box-shadow: {SHADOW}; }}
  div[data-testid="stForm"] {{ background: {SURFACE}; border-radius: 12px; border: 1px solid {CARD_BORDER};
      box-shadow: {SHADOW}; }}

  /* ---------- header / hero ---------- */
  .rl-eyebrow {{ font-size: 0.74rem; font-weight: 700; letter-spacing: 0.1em; text-transform: uppercase;
                 color: {BLUE}; margin-bottom: 0.25rem; display: flex; align-items: center; gap: 0.45rem; }}
  .rl-eyebrow::before {{ content: ""; width: 18px; height: 3px; border-radius: 2px; background: {BLUE}; }}
  .rl-title {{ font-size: 1.95rem; font-weight: 750; margin: 0 0 0.25rem 0; line-height: 1.2; color: {INK}; }}
  .rl-subtitle {{ color: {INK_2}; font-size: 1rem; margin-bottom: 0.9rem; max-width: 62rem; line-height: 1.55; }}
  .rl-hero {{ position: relative; overflow: hidden; border-radius: 16px; padding: 1.7rem 2rem 1.6rem 2rem;
              margin-bottom: 1.3rem; color: #ffffff;
              background: radial-gradient(circle at 90% 10%, rgba(127,224,200,0.22) 0, rgba(127,224,200,0) 40%),
                          linear-gradient(120deg, {NAVY} 0%, #15457a 55%, #1d5fa8 100%);
              box-shadow: 0 10px 30px rgba(14,42,71,0.22); }}
  .rl-hero::after {{ content: ""; position: absolute; right: -70px; bottom: -110px; width: 300px; height: 300px;
                     border-radius: 50%; border: 42px solid rgba(255,255,255,0.05); }}
  .rl-hero .rl-eyebrow {{ color: #8fd3ff; }}
  .rl-hero .rl-eyebrow::before {{ background: #8fd3ff; }}
  .rl-hero .rl-title {{ color: #ffffff; font-size: 2.15rem; }}
  .rl-hero .rl-subtitle {{ color: #cfe0f3; max-width: 44rem; margin-bottom: 0.8rem; }}
  .rl-hero-grid {{ display: flex; gap: 1.5rem; align-items: flex-end; justify-content: space-between;
                   flex-wrap: wrap; position: relative; z-index: 1; }}
  .rl-hero-stats {{ display: flex; gap: 0.6rem; flex-wrap: wrap; }}
  .rl-hero-stat {{ background: rgba(255,255,255,0.09); border: 1px solid rgba(255,255,255,0.15); border-radius: 12px;
                   padding: 0.6rem 0.9rem; min-width: 7rem; }}
  .rl-hero-stat .v {{ font-size: 1.25rem; font-weight: 700; color: #fff; font-variant-numeric: tabular-nums; }}
  .rl-hero-stat .l {{ font-size: 0.7rem; color: #b8cde6; text-transform: uppercase; letter-spacing: 0.06em; }}
  .rl-badges {{ display: flex; flex-wrap: wrap; gap: 0.4rem; margin-bottom: 1.1rem; }}
  .rl-hero .rl-badges {{ margin: 0; }}
  .rl-badge {{ display: inline-flex; align-items: center; gap: 0.35rem; font-size: 0.78rem; color: {INK};
               background: #ffffff; border: 1px solid rgba(11,11,11,0.08); border-radius: 999px;
               padding: 0.2rem 0.7rem; box-shadow: 0 1px 2px rgba(16,24,40,0.04); }}
  .rl-badge.hist {{ background: #eef5fd; border-color: #cce3fd; color: #0f4a96; }}
  .rl-badge.sim {{ background: #fff6e0; border-color: #f7d58a; color: #7a5200; }}
  .rl-badge.live {{ background: #e9f8ee; border-color: #a9e2b4; color: #0b6b22; }}
  .rl-hero .rl-badge {{ background: rgba(255,255,255,0.1); border-color: rgba(255,255,255,0.2); color: #eaf2fb;
                        box-shadow: none; }}

  /* ---------- KPI cards ---------- */
  .rl-card {{ background: {SURFACE}; border: 1px solid {CARD_BORDER}; border-radius: 12px; min-height: 7.2rem;
              padding: 0.9rem 1rem 0.75rem 1.05rem; height: 100%; box-shadow: {SHADOW}; position: relative; margin-bottom: 0.5rem;
              transition: box-shadow .15s ease, transform .15s ease; }}
  .rl-card:hover {{ box-shadow: 0 8px 20px rgba(16,24,40,0.10); transform: translateY(-1px); }}
  .rl-card .top {{ display: flex; align-items: center; justify-content: space-between; gap: 0.5rem; }}
  .rl-card .lbl {{ font-size: 0.8rem; color: {INK_2}; font-weight: 560; display: flex; gap: 0.35rem; align-items: center; }}
  .rl-card .ico {{ width: 2rem; height: 2rem; border-radius: 9px; display: inline-flex; align-items: center;
                   justify-content: center; flex-shrink: 0; }}
  .rl-card .ico svg {{ width: 1.1rem; height: 1.1rem; }}
  .rl-card .val {{ font-size: 1.6rem; font-weight: 720; color: {INK}; margin-top: 0.3rem;
                   font-variant-numeric: tabular-nums; line-height: 1.2; }}
  .rl-card .row {{ display: flex; align-items: flex-end; justify-content: space-between; gap: 0.4rem; }}
  .rl-card .sub {{ font-size: 0.76rem; color: {INK_2}; margin-top: 0.3rem; }}
  .rl-card .spark {{ display: block; width: 100%; height: 26px; margin-top: 0.45rem; }}
  .rl-delta {{ display: inline-flex; align-items: center; gap: 0.15rem; font-size: 0.72rem; font-weight: 650;
               border-radius: 999px; padding: 0.06rem 0.45rem; margin-left: 0.4rem; vertical-align: middle; }}
  .rl-delta.up {{ color: #006c10; background: #e7f6ea; }}
  .rl-delta.down {{ color: #b42318; background: #fdecea; }}
  .rl-delta.flat {{ color: {INK_2}; background: #f0f2f5; }}
  .rl-card.accent::before, .rl-card.sim::before, .rl-card.obs::before {{ content: ""; position: absolute; left: 0;
      top: 16px; bottom: 16px; width: 3px; border-radius: 0 3px 3px 0; background: {BLUE}; }}
  .rl-card.sim::before {{ background: {STATUS['warning']}; }}
  .rl-card.obs::before {{ background: {AQUA}; }}
  .rl-help {{ cursor: help; color: #9a9a9a; font-size: 0.66rem; border: 1px solid #d5d5d5; border-radius: 50%;
              width: 0.95rem; height: 0.95rem; display: inline-flex; align-items: center; justify-content: center; }}

  /* ---------- callouts, insights, sections ---------- */
  .rl-callout {{ border: 1px solid #d6e6fb; border-left: 4px solid {BLUE}; background: #f5f9fe; padding: 0.75rem 1rem;
                 border-radius: 10px; margin: 0.4rem 0 0.9rem 0; font-size: 0.9rem; color: {INK}; line-height: 1.5; }}
  .rl-callout.warn {{ border-color: #f6e2b0; border-left-color: {STATUS['warning']}; background: #fffaf0; }}
  .rl-callout.danger {{ border-color: #f5cfcf; border-left-color: {STATUS['critical']}; background: #fdf3f3; }}
  .rl-callout.ok {{ border-color: #c9ecd1; border-left-color: {STATUS['good']}; background: #f1fbf3; }}
  .rl-insight {{ display: flex; gap: 0.75rem; align-items: flex-start; background: {SURFACE}; border: 1px solid {CARD_BORDER};
                 border-radius: 12px; padding: 0.7rem 0.9rem; margin-bottom: 0.5rem; box-shadow: {SHADOW};
                 font-size: 0.88rem; line-height: 1.45; color: {INK}; }}
  .rl-insight .n {{ min-width: 1.7rem; height: 1.7rem; border-radius: 8px; background: #eef5fd; color: {BLUE};
                    font-weight: 700; font-size: 0.8rem; display: inline-flex; align-items: center; justify-content: center; }}
  .rl-step {{ display: flex; gap: 0.6rem; align-items: flex-start; margin: 0.3rem 0; font-size: 0.92rem; }}
  .rl-step .n {{ background: {BLUE}; color: white; border-radius: 50%; min-width: 1.35rem; height: 1.35rem;
                 font-size: 0.75rem; display: inline-flex; align-items: center; justify-content: center;
                 font-weight: 600; margin-top: 0.1rem; }}
  .rl-section {{ font-size: 1.08rem; font-weight: 700; margin: 1.6rem 0 0.15rem 0; color: {INK};
                 display: flex; align-items: center; gap: 0.55rem; }}
  .rl-section::before {{ content: ""; width: 4px; height: 1.05rem; border-radius: 2px;
                         background: linear-gradient(180deg, {BLUE}, {AQUA}); }}
  .rl-section-sub {{ color: {INK_2}; font-size: 0.86rem; margin: 0 0 0.7rem 0.85rem; }}
  .rl-status {{ display: inline-flex; align-items: center; gap: 0.4rem; font-weight: 600; }}
  .rl-dot {{ width: 0.6rem; height: 0.6rem; border-radius: 50%; display: inline-block;
             box-shadow: 0 0 0 3px rgba(0,0,0,0.05); }}
  .rl-footer {{ color: {INK_2}; font-size: 0.78rem; margin-top: 2.5rem; border-top: 1px solid #e3e7ee;
                padding-top: 0.9rem; }}
  .stButton > button, .stDownloadButton > button {{ border-radius: 8px; }}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
