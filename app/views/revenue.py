"""Revenue Drivers: countries, products, customer types, order value."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components import data, ui
from components.theme import AQUA, BLUE, INK_2

ui.page_header(
    "Revenue drivers",
    "Where does the revenue come from?",
    "Break net revenue down by country, product and customer type. All views respect the period and country filters.",
    ui.HIST_BADGES,
)
f = ui.filter_bar()
k = data.cached_query("kpis", f)
if not k["orders"]:
    ui.empty_state()
    st.stop()

ui.section("Countries")
ctry = data.cached_query("revenue_by_country", f)
c1, c2 = st.columns([3, 2], gap="large")
with c1:
    excl = st.toggle("Exclude United Kingdom (home market) to compare international markets",
                     value=len(ctry) > 1 and "United Kingdom" in set(ctry.country))
    view = ctry[ctry.country != "United Kingdom"] if excl else ctry
    view = view.head(12)
    if view.empty:
        ui.empty_state("No countries left after excluding the United Kingdom.")
    else:
        fig = go.Figure(go.Bar(
            y=view.country, x=view.net_revenue, orientation="h", marker=dict(color=BLUE, cornerradius=3),
            customdata=view[["orders", "customers", "aov"]].to_numpy(),
            hovertemplate="<b>%{y}</b><br>Net £%{x:,.0f}<br>Orders %{customdata[0]:,}<br>Customers "
                          "%{customdata[1]:,}<br>AOV £%{customdata[2]:,.0f}<extra></extra>"))
        fig.update_layout(title="Net revenue by country (top 12)", height=400, yaxis_autorange="reversed",
                          xaxis_tickprefix="£", xaxis_tickformat="~s")
        ui.chart(fig)
with c2:
    uk = ctry.loc[ctry.country == "United Kingdom", "net_revenue"].sum()
    ui.kpi_row([ui.kpi_card("UK share of net revenue", ui.pct(uk / ctry.net_revenue.sum()) if ctry.net_revenue.sum() else "—",
                            f"{len(ctry)} countries in view", icon="chart", tint="blue")])
    st.write("")
    st.dataframe(ctry.head(15)[["country", "net_revenue", "orders", "customers"]], hide_index=True,
                 width="stretch", height=300, column_config={
                     "net_revenue": st.column_config.NumberColumn("Net revenue", format="£%.0f"),
                     "aov": st.column_config.NumberColumn("AOV", format="£%.0f")})
    st.caption("Country = shipping country on the invoice. Large AOVs abroad reflect a few wholesale buyers "
               "(see customer counts).")

ui.section("Products")
c3, c4 = st.columns([3, 2], gap="large")
with c3:
    top = data.cached_query("top_products", f, n=15)
    if top.empty:
        ui.empty_state()
    else:
        labels = [f"{d[:38]}…" if len(d) > 39 else d for d in top.description.str.title()]
        fig = go.Figure(go.Bar(
            y=labels, x=top.net_revenue, orientation="h", marker=dict(color=BLUE, cornerradius=3),
            customdata=top[["stock_code", "units", "returns"]].to_numpy(),
            hovertemplate="<b>%{y}</b> (%{customdata[0]})<br>Net £%{x:,.0f}<br>Units %{customdata[1]:,.0f}"
                          "<br>Returns £%{customdata[2]:,.0f}<extra></extra>"))
        fig.update_layout(title="Top 15 products by net revenue", height=470, yaxis_autorange="reversed",
                          xaxis_tickprefix="£", xaxis_tickformat="~s")
        ui.chart(fig)
with c4:
    par = data.cached_query("product_concentration", f)
    if not par.empty:
        n = int(par.n_products.iloc[0])
        share20 = par.loc[par.product_rank <= max(1, round(0.2 * n)), "cum_share"].max()
        fig = go.Figure(go.Scatter(x=par.product_rank / n, y=par.cum_share, mode="lines",
                                   line=dict(color=AQUA, width=2),
                                   hovertemplate="Top %{x:.0%} of products → %{y:.0%} of gross sales<extra></extra>"))
        fig.add_shape(type="line", x0=0.2, x1=0.2, y0=0, y1=1, line=dict(color="#c2c2c2", dash="dot", width=1))
        fig.update_layout(title="Product concentration (Pareto)", height=300, xaxis_tickformat=".0%",
                          yaxis_tickformat=".0%", xaxis_title="Share of products (ranked)",
                          yaxis_title="Cumulative share of gross sales")
        ui.chart(fig)
        ui.callout(f"The top 20% of {n:,} products generate <b>{share20:.0%}</b> of gross sales in this view.")

ui.section("Customer types and order value")
c5, c6 = st.columns(2, gap="large")
with c5:
    ot = data.cached_query("one_time_vs_repeat", f)
    if ot.empty:
        ui.empty_state("No identified customers in this view.")
    else:
        ot["customer_share"] = ot.customers / ot.customers.sum()
        ot["sales_share"] = ot.gross_sales / ot.gross_sales.sum()
        fig = go.Figure()
        fig.add_trace(go.Bar(x=ot.customer_type, y=ot.customer_share, name="Share of customers",
                             marker=dict(color="#b5b5b5", cornerradius=4), text=[f"{v:.0%}" for v in ot.customer_share],
                             textposition="outside", hovertemplate="%{x}: %{y:.1%} of customers<extra></extra>"))
        fig.add_trace(go.Bar(x=ot.customer_type, y=ot.sales_share, name="Share of gross sales",
                             marker=dict(color=BLUE, cornerradius=4), text=[f"{v:.0%}" for v in ot.sales_share],
                             textposition="outside", hovertemplate="%{x}: %{y:.1%} of gross sales<extra></extra>"))
        fig.update_layout(title="One-time vs repeat customers (lifetime order count)", barmode="group", height=330,
                          yaxis=dict(tickformat=".0%", range=[0, 1.12]))
        ui.chart(fig)
with c6:
    trend = data.cached_query("monthly_trend", f)
    trend["month"] = pd.to_datetime(trend["month"])
    full = trend[~trend.is_partial_month.fillna(False).astype(bool)]
    fig = go.Figure(go.Scatter(x=full.month, y=full.aov, mode="lines+markers", line=dict(color=BLUE, width=2),
                               marker=dict(size=8), hovertemplate="%{x|%b %Y}: £%{y:,.0f}<extra></extra>"))
    fig.update_layout(title="Average order value by month (complete months)", height=330, yaxis_tickprefix="£",
                      yaxis_rangemode="tozero")
    ui.chart(fig)
st.caption("One-time / repeat is based on each customer's lifetime number of orders (Dec 2009 – Dec 2011). "
           "Differences between groups are associations, not causal effects.")
ui.footer()
