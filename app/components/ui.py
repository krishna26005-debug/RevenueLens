"""Reusable layout pieces: headers, KPI cards, callouts, filters, formatting."""
from __future__ import annotations

import html
import math
from datetime import date

import pandas as pd
import streamlit as st

from components import data
from revenuelens.analytics.queries import Filters
from revenuelens.config import DATASET


# -- formatting -------------------------------------------------------------------
def money(x, decimals: int = 0) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    sign = "−" if x < 0 else ""
    x = abs(x)
    if x >= 1_000_000:
        return f"{sign}£{x / 1_000_000:,.2f}M"
    if x >= 10_000:
        return f"{sign}£{x / 1_000:,.1f}k"
    return f"{sign}£{x:,.{decimals}f}"


def num(x) -> str:
    return "—" if x is None else f"{x:,.0f}"


def pct(x, decimals: int = 1) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    return f"{100 * x:.{decimals}f}%"


# -- layout ----------------------------------------------------------------------
def page_header(eyebrow: str, title: str, subtitle: str, badges: list[tuple[str, str]] | None = None) -> None:
    b = "".join(f'<span class="rl-badge {cls}">{html.escape(text)}</span>' for text, cls in (badges or []))
    st.markdown(
        f'<div class="rl-eyebrow">{html.escape(eyebrow)}</div>'
        f'<div class="rl-title">{html.escape(title)}</div>'
        f'<div class="rl-subtitle">{subtitle}</div>'
        + (f'<div class="rl-badges">{b}</div>' if b else ""),
        unsafe_allow_html=True,
    )


HIST_BADGES = [("● Historical data, Dec 2009 – Dec 2011 (not live)", "hist"),
               ("UCI Online Retail II · CC BY 4.0", ""), ("All amounts in GBP (£)", "")]


def hero(eyebrow: str, title: str, subtitle: str, stats: list[tuple[str, str]],
         badges: list[str] | None = None) -> None:
    """Dark banner used at the top of the landing page."""
    s = "".join(f'<div class="rl-hero-stat"><div class="v">{html.escape(v)}</div>'
                f'<div class="l">{html.escape(lbl)}</div></div>' for v, lbl in stats)
    b = "".join(f'<span class="rl-badge">{html.escape(t)}</span>' for t in (badges or []))
    st.markdown(
        f'<div class="rl-hero"><div class="rl-eyebrow">{html.escape(eyebrow)}</div>'
        f'<div class="rl-title">{html.escape(title)}</div><div class="rl-subtitle">{subtitle}</div>'
        f'<div class="rl-hero-grid"><div class="rl-badges">{b}</div><div class="rl-hero-stats">{s}</div></div></div>',
        unsafe_allow_html=True,
    )


def sparkline(values, color: str = "#257de0") -> str:
    """Tiny inline SVG trend line (no axes) for KPI cards."""
    vals = [float(v) for v in values if v is not None and not (isinstance(v, float) and math.isnan(v))]
    if len(vals) < 2:
        return ""
    w, h, pad = 200, 26, 2
    lo, hi = min(vals), max(vals)
    rng = (hi - lo) or 1.0
    pts = [(pad + i * (w - 2 * pad) / (len(vals) - 1), h - pad - (v - lo) / rng * (h - 2 * pad))
           for i, v in enumerate(vals)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = f"{pts[0][0]:.1f},{h} " + line + f" {pts[-1][0]:.1f},{h}"
    return (f'<svg class="spark" viewBox="0 0 {w} {h}" preserveAspectRatio="none" aria-hidden="true">'
            f'<polygon points="{area}" fill="{color}" fill-opacity="0.10"/>'
            f'<polyline points="{line}" fill="none" stroke="{color}" stroke-width="1.8" '
            f'stroke-linejoin="round" stroke-linecap="round"/>'
            f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="2.4" fill="{color}"/></svg>')


def delta_badge(change: float | None, higher_is_better: bool = True, label: str = "") -> str:
    """Pill showing relative change; colour + arrow + text, never colour alone."""
    if change is None or (isinstance(change, float) and math.isnan(change)):
        return ""
    if abs(change) < 0.005:
        cls, arrow = "flat", "→"
    else:
        good = (change > 0) == higher_is_better
        cls, arrow = ("up" if good else "down"), ("▲" if change > 0 else "▼")
    tip = f' title="{html.escape(label)}"' if label else ""
    return f'<span class="rl-delta {cls}"{tip}>{arrow} {abs(change) * 100:.1f}%</span>'


def kpi_card(label: str, value: str, sub: str = "", help_text: str = "", kind: str = "accent",
             icon: str | None = None, tint: str = "blue", spark: str = "", delta: str = "") -> str:
    from components.theme import ICON_TINTS, icon_svg

    tip = f'<span class="rl-help" title="{html.escape(help_text)}">?</span>' if help_text else ""
    ico = ""
    if icon:
        fg, bg = ICON_TINTS.get(tint, ICON_TINTS["blue"])
        ico = f'<span class="ico" style="color:{fg};background:{bg}">{icon_svg(icon)}</span>'
    return (f'<div class="rl-card {kind}"><div class="top"><div class="lbl">{html.escape(label)} {tip}</div>{ico}</div>'
            f'<div class="val">{html.escape(value)}{delta}</div>'
            f'<div class="sub">{html.escape(sub)}</div>{spark}</div>')


def insight_cards(lines: list[str]) -> None:
    import re
    out = []
    for i, line in enumerate(lines, start=1):
        text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(line))
        out.append(f'<div class="rl-insight"><span class="n">{i}</span><span>{text}</span></div>')
    st.markdown("".join(out), unsafe_allow_html=True)


def kpi_row(cards: list[str]) -> None:
    cols = st.columns(len(cards), gap="small")
    for c, card in zip(cols, cards):
        c.markdown(card, unsafe_allow_html=True)


def callout(text: str, kind: str = "") -> None:
    st.markdown(f'<div class="rl-callout {kind}">{text}</div>', unsafe_allow_html=True)


def section(title: str, sub: str = "") -> None:
    st.markdown(f'<div class="rl-section">{html.escape(title)}</div>'
                + (f'<div class="rl-section-sub">{sub}</div>' if sub else ""), unsafe_allow_html=True)


def footer() -> None:
    st.markdown(
        f'<div class="rl-footer">Data: {DATASET.citation} '
        f'<a href="{DATASET.page_url}" target="_blank">{DATASET.page_url}</a> · '
        f'Licensed {DATASET.license}; transformed (cleaned and aggregated) for this project. '
        "RevenueLens is a portfolio project; figures describe a historical dataset, not a live business.</div>",
        unsafe_allow_html=True,
    )


def chart(fig, key: str | None = None) -> None:
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False, "modeBarButtonsToRemove":
                                                  ["lasso2d", "select2d", "autoScale2d"]}, key=key)


# -- filters ---------------------------------------------------------------------
def _month_options() -> list[date]:
    b = data.bounds()
    months = pd.date_range(b["min_month"], b["max_month"], freq="MS")
    return [m.date() for m in months]


def filter_bar(show_dates: bool = True, show_countries: bool = True, date_label: str = "Period") -> Filters:
    """One row of filters above the charts. Values persist across pages."""
    months = _month_options()
    countries_all = data.bounds()["countries"]
    ss = st.session_state
    ss.setdefault("f_range", (months[0], months[-1]))
    ss.setdefault("f_countries", [])

    cols = st.columns([3, 3, 1]) if show_dates and show_countries else st.columns([5, 1])
    i = 0
    if show_dates:
        rng = cols[i].select_slider(date_label, options=months, value=ss["f_range"],
                                    format_func=lambda d: d.strftime("%b %Y"), key="w_range")
        ss["f_range"] = rng
        i += 1
    if show_countries:
        sel = cols[i].multiselect("Countries", countries_all, default=ss["f_countries"],
                                  placeholder="All countries", key="w_countries")
        ss["f_countries"] = sel
        i += 1
    with cols[i]:
        st.write("")
        st.write("")
        if st.button("Reset", key="w_reset", help="Clear filters"):
            ss["f_range"] = (months[0], months[-1])
            ss["f_countries"] = []
            for k in ("w_range", "w_countries"):
                ss.pop(k, None)
            st.rerun()
    start, end = ss["f_range"] if show_dates else (months[0], months[-1])
    return Filters(start, end, tuple(sorted(ss["f_countries"])) if show_countries else ())


def describe_filters(f: Filters) -> str:
    c = "all countries" if not f.countries else (", ".join(f.countries) if len(f.countries) <= 3
                                                 else f"{len(f.countries)} countries")
    return f"{f.start:%b %Y} – {f.end:%b %Y} · {c}"


def empty_state(message: str = "No data matches the current filters. Try widening the period or clearing the country filter.") -> None:
    callout("ⓘ " + message, "warn")
