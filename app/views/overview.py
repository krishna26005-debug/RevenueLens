"""Executive Overview: what happened to revenue and customers, at a glance."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components import data, ui
from components.theme import AQUA, BLUE, INK_2, MUTED_FILL
from revenuelens.analytics.queries import Filters

ui.hero(
    "Executive overview",
    "Who buys, how much, and who keeps coming back",
    "RevenueLens turns two years of transactions from a UK online gift wholesaler into retention decisions: "
    "track revenue and repeat purchasing, find the customers that matter, and plan a limited retention budget.",
    stats=[("£18.98M", "Net revenue"), ("39.5k", "Orders"), ("5,852", "Customers"), ("25", "Months")],
    badges=["● Historical data · Dec 2009 – Dec 2011 · not live", "UCI Online Retail II · CC BY 4.0",
            "Amounts in GBP"],
)

with st.expander("**Start here** — a 3-minute tour", expanded=False):
    st.markdown(
        '<div class="rl-step"><span class="n">1</span><span><b>This page</b>: KPIs and trends. Change the period or '
        "countries — every number and insight recalculates.</span></div>"
        '<div class="rl-step"><span class="n">2</span><span><b>Customer Retention</b>: the cohort heatmap shows '
        "how many new customers come back in later months.</span></div>"
        '<div class="rl-step"><span class="n">3</span><span><b>Customer Segments</b>: RFM groups such as '
        "Champions and At Risk, and how much revenue each one drives.</span></div>"
        '<div class="rl-step"><span class="n">4</span><span><b>Inactivity Prediction</b>: a model that flags '
        "customers likely to stop ordering, tested on a later period it never saw.</span></div>"
        '<div class="rl-step"><span class="n">5</span><span><b>Campaign Simulator</b>: compare targeting rules on '
        "past outcomes, then try your own budget assumptions.</span></div>",
        unsafe_allow_html=True,
    )

f = ui.filter_bar()
k = data.cached_query("kpis", f)
if not k["orders"]:
    ui.empty_state()
    st.stop()

# Comparison with the previous period of equal length, when the data covers it.
n_months = (f.end.year - f.start.year) * 12 + f.end.month - f.start.month + 1
prior_start = (pd.Timestamp(f.start) - pd.DateOffset(months=n_months)).date()
prior_end = (pd.Timestamp(f.start) - pd.DateOffset(months=1)).date()
has_prior = prior_start >= pd.Timestamp(data.bounds()["min_month"]).date()
kp = data.cached_query("kpis", Filters(prior_start, prior_end, f.countries)) if has_prior else None
prior_label = f"vs {prior_start:%b %Y} – {prior_end:%b %Y}"


def change(key: str):
    if not kp or not kp.get(key) or k.get(key) is None:
        return None
    return k[key] / kp[key] - 1


trend = data.cached_query("monthly_trend", f)
trend["month"] = pd.to_datetime(trend["month"])
partial = trend["is_partial_month"].fillna(False).astype(bool)
full = trend[~partial]

ui.kpi_row([
    ui.kpi_card("Net revenue", ui.money(k["net_revenue"]), f"Gross {ui.money(k['gross_sales'])} − returns",
                "Gross merchandise sales minus returned value (credit notes), all customers incl. those without an ID.",
                icon="revenue", tint="blue", spark=ui.sparkline(full.net_revenue, BLUE),
                delta=ui.delta_badge(change("net_revenue"), True, prior_label)),
    ui.kpi_card("Orders", ui.num(k["orders"]), f"Avg. order value {ui.money(k['aov'])}",
                "Orders = invoices with at least one merchandise sale line. AOV = gross sales / orders.",
                icon="orders", tint="violet", spark=ui.sparkline(full.orders, "#6a4ce2"),
                delta=ui.delta_badge(change("orders"), True, prior_label)),
    ui.kpi_card("Customers", ui.num(k["customers"]), "Identified, ≥1 order",
                "Distinct customer IDs with at least one order in the period. Orders without an ID are excluded.",
                icon="customers", tint="aqua", spark=ui.sparkline(full.active_customers, "#00a383"),
                delta=ui.delta_badge(change("customers"), True, prior_label)),
    ui.kpi_card("Repeat rate", ui.pct(k["repeat_rate"]), "≥2 orders in the period",
                "Share of active customers who placed two or more orders within the selected period.",
                icon="repeat", tint="orange", spark='<svg class="spark" aria-hidden="true"></svg>', delta=ui.delta_badge(change("repeat_rate"), True, prior_label)),
    ui.kpi_card("Return rate", ui.pct(k["return_rate"]), f"{ui.money(k['returns'])} returned",
                "Returned value as a share of gross sales. Returns are dated by credit-note date.",
                icon="returns", tint="slate", spark=ui.sparkline(full.returns, "#64748b"),
                delta=ui.delta_badge(change("return_rate"), False, prior_label)),
])
st.caption(f"Showing {ui.describe_filters(f)}"
           + (f" · change badges compare with {prior_start:%b %Y} – {prior_end:%b %Y}" if has_prior
              else " · narrow the period to compare with the previous one")
           + f" · {ui.pct(k['unidentified_share'])} of gross sales have no customer ID (in revenue, not in customer "
             "metrics). Sparklines show complete months.")


c1, c2 = st.columns([3, 2], gap="large")
with c1:
    fig = go.Figure(go.Bar(
        x=trend["month"], y=trend["net_revenue"],
        marker=dict(color=[MUTED_FILL if p else BLUE for p in partial], cornerradius=4),
        customdata=trend[["gross_sales", "returns", "orders"]].to_numpy(),
        hovertemplate="<b>%{x|%b %Y}</b><br>Net revenue £%{y:,.0f}<br>Gross £%{customdata[0]:,.0f}"
                      "<br>Returns £%{customdata[1]:,.0f}<br>Orders %{customdata[2]:,}<extra></extra>",
    ))
    fig.update_layout(title="Monthly net revenue", height=340, showlegend=False)
    fig.update_yaxes(tickprefix="£", tickformat="~s")
    if partial.any():
        m = trend.loc[partial, "month"].iloc[0]
        fig.add_annotation(x=m, y=trend.loc[partial, "net_revenue"].iloc[0], text="partial", xanchor="right",
                           showarrow=False, yshift=12, font=dict(size=11, color=INK_2))
    ui.chart(fig)
with c2:
    fig = go.Figure()
    for col, name, color in (("active_customers", "Active customers", BLUE), ("new_customers", "New customers", AQUA)):
        fig.add_trace(go.Scatter(
            x=trend["month"], y=trend[col], name=name, mode="lines+markers", line=dict(color=color, width=2),
            # partial month drawn as a hollow marker so its drop is not mistaken for a real decline
            marker=dict(size=8, color=["white" if p else color for p in partial], line=dict(color=color, width=2)),
            hovertemplate="%{x|%b %Y}: %{y:,} " + name.split()[0].lower() + "<extra></extra>"))
    fig.update_layout(title="Customers per month", height=340, yaxis_title="Customers", hovermode="x unified")
    ui.chart(fig)
st.caption("December 2011 contains only 9 days of data (lighter bar, hollow markers). December 2009 'new customers' include "
           "existing customers seen for the first time, because the data starts then.")

c3, c4 = st.columns([3, 2], gap="large")
with c3:
    ui.section("Where revenue comes from", "RFM segment share of customers vs. share of observed net revenue "
               "(country filter applies; segments are scored as of 10 Dec 2011).")
    seg = data.cached_query("rfm_segments", f)
    if seg.empty:
        ui.empty_state()
    else:
        fig = go.Figure()
        fig.add_trace(go.Bar(y=seg.segment, x=seg.customer_share, name="Share of customers", orientation="h",
                             marker=dict(color="#b5b5b5", cornerradius=3),
                             hovertemplate="%{y}: %{x:.1%} of customers<extra></extra>"))
        fig.add_trace(go.Bar(y=seg.segment, x=seg.revenue_share, name="Share of net revenue", orientation="h",
                             marker=dict(color=BLUE, cornerradius=3),
                             hovertemplate="%{y}: %{x:.1%} of net revenue<extra></extra>"))
        fig.update_layout(barmode="group", height=380, xaxis_tickformat=".0%", yaxis_autorange="reversed",
                          margin=dict(t=30), bargap=0.3, bargroupgap=0.08)
        ui.chart(fig)
with c4:
    ui.section("Key insights", "Generated from the filtered data.")
    ui.insight_cards(data.cached_query("insights", f))
    ui.callout("These are observational patterns. They describe what happened; they do not show what "
               "caused it.", "")

with st.expander("Metric definitions"):
    st.markdown("""
| Metric | Definition |
|---|---|
| Gross sales | Σ quantity × unit price over merchandise sale lines (non-cancelled invoices, quantity > 0, price > 0) |
| Returns | Σ value of merchandise lines on cancellation invoices (prefix "C"), dated by credit-note date |
| Net revenue | Gross sales − returns. Postage, fees, manual adjustments and bad-debt entries are excluded |
| Order | An invoice with at least one merchandise sale line |
| Average order value | Gross sales ÷ orders |
| Active customers | Distinct customer IDs with ≥1 order in the period |
| Repeat customer rate | Active customers with ≥2 orders in the period ÷ active customers |
| New customers | Customers whose first observed order falls in that month |
""")
ui.footer()
