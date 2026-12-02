"""Customer Segments: RFM segmentation."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components import data, ui
from components.theme import SEGMENT_COLORS, SEQUENTIAL
from revenuelens.analytics.queries import SEGMENT_ORDER

ui.page_header(
    "Customer segments",
    "Which customers matter most — and which are slipping away?",
    "Every identified customer is scored 1–5 on <b>R</b>ecency (days since last order), <b>F</b>requency "
    "(number of orders) and <b>M</b>onetary value (net spend), as of 10 Dec 2011, then mapped to a segment.",
    ui.HIST_BADGES,
)
f = ui.filter_bar(show_dates=False)
st.caption("Segments use each customer's full history, so only the country filter applies here.")
seg = data.cached_query("rfm_segments", f)
if seg.empty:
    ui.empty_state()
    st.stop()

tot_c, tot_r = int(seg.customers.sum()), float(seg.net_revenue.sum())
top = seg.set_index("segment")
champ = top.loc["Champions"] if "Champions" in top.index else None
risk = top.loc[[s for s in ("At Risk", "Cannot Lose Them") if s in top.index]]
ui.kpi_row([
    ui.kpi_card("Customers scored", ui.num(tot_c), "identified, ≥1 order", icon="customers", tint="blue"),
    ui.kpi_card("Champions' revenue share", ui.pct(champ.revenue_share) if champ is not None else "—",
                f"from {ui.pct(champ.customer_share)} of customers" if champ is not None else "", icon="revenue", tint="aqua"),
    ui.kpi_card("At Risk + Cannot Lose Them", ui.num(risk.customers.sum()),
                f"{ui.money(risk.net_revenue.sum())} historical net revenue",
                "Customers who used to buy several times but have not ordered recently.", icon="shield", tint="orange"),
    ui.kpi_card("Median recency (all)", f"{data.cached_query('rfm_customers', f, limit=100000).recency_days.median():.0f} days",
                "since last order, as of 10 Dec 2011", icon="clock", tint="violet"),
])
st.write("")

c1, c2 = st.columns(2, gap="large")
order = [s for s in SEGMENT_ORDER if s in top.index]
colors = [SEGMENT_COLORS[s] for s in order]
with c1:
    fig = go.Figure(go.Bar(
        y=order, x=top.loc[order, "customers"], orientation="h", marker=dict(color=colors, cornerradius=3),
        text=[f"{v:,} ({s:.0%})" for v, s in zip(top.loc[order, "customers"], top.loc[order, "customer_share"])],
        textposition="outside", cliponaxis=False,
        hovertemplate="%{y}: %{x:,} customers<extra></extra>"))
    fig.update_layout(title="Customers per segment", height=360, yaxis_autorange="reversed", showlegend=False,
                      xaxis=dict(showticklabels=False, showgrid=False), margin=dict(r=70))
    ui.chart(fig)
with c2:
    fig = go.Figure(go.Bar(
        y=order, x=top.loc[order, "net_revenue"], orientation="h", marker=dict(color=colors, cornerradius=3),
        text=[f"{ui.money(v)} ({s:.0%})" for v, s in zip(top.loc[order, "net_revenue"], top.loc[order, "revenue_share"])],
        textposition="outside", cliponaxis=False,
        hovertemplate="%{y}: £%{x:,.0f} net revenue<extra></extra>"))
    fig.update_layout(title="Observed net revenue per segment (lifetime)", height=360, yaxis_autorange="reversed",
                      showlegend=False, xaxis=dict(showticklabels=False, showgrid=False), margin=dict(r=90))
    ui.chart(fig)

ui.section("Segment profiles")
prof = seg[["segment", "customers", "customer_share", "revenue_share", "median_recency_days", "median_orders",
            "description"]]
st.dataframe(prof, hide_index=True, width="stretch", column_config={
    "segment": "Segment", "customers": st.column_config.NumberColumn("Customers", format="%d"),
    "customer_share": st.column_config.ProgressColumn("% customers", format="percent", min_value=0, max_value=1),
    "revenue_share": st.column_config.ProgressColumn("% net revenue", format="percent", min_value=0, max_value=1),
    "median_recency_days": st.column_config.NumberColumn("Median recency (days)", format="%d"),
    "median_orders": st.column_config.NumberColumn("Median orders", format="%.0f"),
    "description": st.column_config.TextColumn("What it means / suggested action", width="large"),
})

a, b = st.columns([2, 3], gap="large")
with a:
    ui.section("Recency × Frequency grid", "Number of customers per R and F score (5 = best).")
    cust = data.cached_query("rfm_customers", f, limit=100000)
    rfm = data.db().cursor().execute("SELECT customer_id, r_score, f_score FROM customer_rfm").df()
    g = cust[["customer_id"]].merge(rfm, on="customer_id")
    grid = g.pivot_table(index="r_score", columns="f_score", values="customer_id", aggfunc="count").reindex(
        index=range(5, 0, -1), columns=range(1, 6)).fillna(0)
    fig = go.Figure(go.Heatmap(z=grid.to_numpy(), x=[f"F{c}" for c in grid.columns], y=[f"R{r}" for r in grid.index],
                               text=grid.astype(int).to_numpy(), texttemplate="%{text}", xgap=2, ygap=2,
                               colorscale=[[i / (len(SEQUENTIAL) - 1), c] for i, c in enumerate(SEQUENTIAL)],
                               showscale=False, hovertemplate="%{y} %{x}: %{z:,} customers<extra></extra>"))
    fig.update_layout(height=330, margin=dict(t=10), xaxis_title="Frequency score", yaxis_title="Recency score")
    ui.chart(fig)
with b:
    ui.section("Explore a segment", "Top customers by net value (pseudonymous dataset IDs).")
    choice = st.selectbox("Segment", order, index=order.index("At Risk") if "At Risk" in order else 0)
    tbl = data.cached_query("rfm_customers", f, segment=choice, limit=200)
    st.dataframe(tbl[["customer_id", "country", "rfm_code", "recency_days", "frequency", "net_value"]], hide_index=True, width="stretch", height=270, column_config={
        "net_value": st.column_config.NumberColumn("Net value", format="£%.0f"),
        "customer_id": "Customer", "rfm_code": "RFM",
        "recency_days": st.column_config.NumberColumn("Days since order"),
        "frequency": st.column_config.NumberColumn("Orders"),
    })
    st.download_button("Download this list (CSV)", tbl.to_csv(index=False).encode(), f"segment_{choice}.csv",
                       "text/csv")

with st.expander("How scores and segments are assigned"):
    st.markdown("""
- **Scores**: `score = 1 + floor(5 × (rank − 1) / N)`, ranking customers from worst to best on each dimension.
  `RANK()` gives tied values the same rank, so customers with identical values always receive the same score
  (28% of customers have exactly one order — they all get F = 1).
- **Recency** = days from the last order to 10 Dec 2011. **Frequency** = number of orders. **Monetary** = net
  spend (gross − returns; can be negative when returns relate to purchases before Dec 2009).
- **Segments** (first matching rule wins): Champions R≥4 & F≥4 · Loyal R≥3 & F≥3 · New R≥4 & F=1 ·
  Promising R≥3 · Cannot Lose Them F≥4 & M≥4 · At Risk F≥3 · Hibernating R=2 · Lost otherwise.
- Customers without a customer ID cannot be segmented (13% of gross sales).
- Segments are descriptive. Moving a customer between segments by intervention has not been tested.
""")
ui.footer()
