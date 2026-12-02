"""Customer Retention: monthly acquisition cohorts."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components import data, ui
from components.theme import BLUE, INK_2, SEQUENTIAL

ui.page_header(
    "Customer retention",
    "Do new customers come back?",
    "Customers are grouped by the month of their <b>first observed order</b> (their cohort). Each cell shows the "
    "share of that cohort who ordered again in a later calendar month.",
    ui.HIST_BADGES,
)
f = ui.filter_bar(date_label="Cohorts that started between")
coh = data.cached_query("cohort_table", f)
if coh.empty:
    ui.empty_state()
    st.stop()

coh["cohort_month"] = pd.to_datetime(coh["cohort_month"])
c1, c2, c3 = st.columns([2, 2, 3])
mode = c1.radio("Show", ["Retention %", "Customer counts"], horizontal=True)
max_k = int(coh.month_offset.max())
horizon = c2.slider("Months after first order", 3, max(3, max_k), min(12, max(3, max_k)))
c3.markdown("")

sizes = coh.groupby("cohort_month").cohort_size.first()
view = coh[coh.month_offset <= horizon]
value_col = "retention_pct" if mode == "Retention %" else "active_customers"
mat = view.pivot(index="cohort_month", columns="month_offset", values=value_col)
partial = view.assign(pp=view.is_partial_period.astype(float)).pivot(
    index="cohort_month", columns="month_offset", values="pp").fillna(0).astype(bool)
counts = view.pivot(index="cohort_month", columns="month_offset", values="active_customers")

# Month 0 is 100% by definition; hide it from the colour scale so later months are readable.
z = mat.drop(columns=0, errors="ignore") if mode == "Retention %" else mat
p = partial.reindex_like(z).fillna(False).astype(bool)
cnt = counts.reindex_like(z)
text = np.where(z.isna(), "", np.where(p, z.round(0).astype("Int64").astype(str) + "*",
                                          z.round(0).astype("Int64").astype(str)))
y_labels = [f"{d:%b %Y} (n={sizes[d]:,})" for d in z.index]
fig = go.Figure(go.Heatmap(
    z=z.to_numpy(dtype=float), x=[f"M{c}" for c in z.columns], y=y_labels,
    text=text, texttemplate="%{text}", textfont=dict(size=10),
    colorscale=[[i / (len(SEQUENTIAL) - 1), c] for i, c in enumerate(SEQUENTIAL)],
    zmin=0, xgap=2, ygap=2, hoverongaps=False,
    customdata=np.dstack([cnt.to_numpy(dtype=float), p.to_numpy()]),
    hovertemplate="<b>%{y}</b><br>%{x}: %{z:.1f}" + ("%" if mode == "Retention %" else " customers")
                  + "<br>Active customers: %{customdata[0]:,.0f}<extra></extra>",
    colorbar=dict(title=dict(text="%" if mode == "Retention %" else "Customers", font=dict(size=11)),
                  thickness=10, len=0.6),
))
fig.update_layout(title="Cohort retention heatmap" + (" (month 0 = 100%, hidden)" if mode == "Retention %" else ""),
                  height=max(420, 22 * len(z) + 120), yaxis_autorange="reversed",
                  xaxis=dict(side="top", title="Months after first order"), margin=dict(t=90))
ui.chart(fig)
st.caption("Blank cells are not yet observable (after the data ends) — they are not zero. "
           "\\* = December 2011, a partial month (9 days), so its value understates true activity. "
           "Mk = k calendar months after the cohort month.")

ui.section("Average retention curve", "Weighted by cohort size; only complete (non-partial) cells are included, "
           "and the Dec 2009 cohort is excluded because it mixes new and pre-existing customers.")
clean = coh[(~coh.is_partial_period) & (coh.cohort_month > "2009-12-01") & (coh.month_offset.between(1, horizon))]
if clean.empty:
    ui.empty_state("Not enough complete cohort periods for the selected filters.")
else:
    curve = (clean.groupby("month_offset")
             .agg(active=("active_customers", "sum"), base=("cohort_size", "sum"), cohorts=("cohort_month", "nunique"))
             .reset_index())
    curve["rate"] = curve.active / curve.base
    a, b = st.columns([3, 2], gap="large")
    with a:
        fig = go.Figure(go.Scatter(
            x=curve.month_offset, y=curve.rate, mode="lines+markers", line=dict(color=BLUE, width=2),
            marker=dict(size=8), customdata=curve[["cohorts", "base"]].to_numpy(),
            hovertemplate="Month %{x}: %{y:.1%}<br>%{customdata[0]} cohorts, %{customdata[1]:,} customers"
                          "<extra></extra>"))
        fig.update_layout(title="Share of a cohort ordering in month k", height=320,
                          xaxis_title="Months after first order", yaxis_tickformat=".0%",
                          yaxis_rangemode="tozero")
        ui.chart(fig)
    with b:
        m1 = curve.loc[curve.month_offset == 1, "rate"]
        m3 = curve.loc[curve.month_offset == 3, "rate"]
        m12 = curve.loc[curve.month_offset == 12, "rate"]
        ui.kpi_row([ui.kpi_card("Month 1", ui.pct(m1.iloc[0]) if len(m1) else "—", "ordered again next month", icon="repeat", tint="blue"),
                    ui.kpi_card("Month 3", ui.pct(m3.iloc[0]) if len(m3) else "—", "ordered in 3rd month", icon="clock", tint="aqua")])
        st.write("")
        ui.kpi_row([ui.kpi_card("Month 12", ui.pct(m12.iloc[0]) if len(m12) else "—", "ordered a year later", icon="repeat", tint="violet"),
                    ui.kpi_card("Cohorts", ui.num(coh.cohort_month.nunique()), "in current filter", icon="customers", tint="slate")])
    ui.callout("<b>How to read this:</b> retention here means <i>active in that month</i>, not <i>continuously "
               "retained</i>. A customer can skip months and still count later, which is why the curve can rise "
               "(e.g. around month 12, when customers return for the next Christmas season).")

with st.expander("Cohort data table"):
    tbl = coh.assign(cohort=coh.cohort_month.dt.strftime("%Y-%m"))[
        ["cohort", "month_offset", "cohort_size", "active_customers", "retention_pct", "is_partial_period"]]
    st.dataframe(tbl, hide_index=True, width="stretch",
                 column_config={"retention_pct": st.column_config.NumberColumn("retention %", format="%.1f")})
ui.footer()
