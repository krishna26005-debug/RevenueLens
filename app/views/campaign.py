"""Campaign Simulator: observed backtest + hypothetical what-if planning."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components import data, ui
from components.theme import DIVERGING, INK_2, METHOD_COLORS
from revenuelens.simulation.campaign import (STRATEGIES, CampaignAssumptions, backtest, simulate,
                                             sensitivity_grid)

NAMES = {"random": "Random", "recency": "Recency rule", "model": "Model risk", "value_at_risk": "Risk × value"}

ui.page_header(
    "Campaign simulator",
    "How should a limited retention budget be spent?",
    "Part 1 checks targeting rules against what customers <b>actually did</b> in a held-out period. Part 2 is a "
    "<b>what-if calculator</b>: its outputs depend entirely on the assumptions you enter.",
    [("Part 1: observed outcomes", "hist"), ("Part 2: hypothetical simulation", "sim")],
)

test = data.read_parquet("predictions_test.parquet")
cur = data.read_parquet("predictions_current.parquet")
meta = data.read_json("model_metadata.json")

# ---------------------------------------------------------------- Part 1: backtest
ui.section("1 · Historical backtest (observed)",
           f"Scores computed with data before {meta['split']['test']}; outcomes = whether each customer actually "
           f"ordered in the following {meta['horizon_days']} days. Population: {len(test):,} customers, "
           f"{int(test.inactive_90d.sum()):,} became inactive.")
cap = st.slider("Customers the team can contact", 100, 2000, 500, step=50, key="bt_cap")
bt = backtest(test, cap)
bt["name"] = bt.strategy.map(NAMES)
c1, c2 = st.columns(2, gap="large")
with c1:
    fig = go.Figure(go.Bar(x=bt.name, y=bt.precision, marker=dict(color=[METHOD_COLORS[s] for s in bt.strategy],
                                                                   cornerradius=4),
                           text=[f"{v:.0%}" for v in bt.precision], textposition="outside",
                           customdata=bt[["observed_inactive", "selected"]].to_numpy(),
                           hovertemplate="%{x}: %{customdata[0]:,} of %{customdata[1]:,} became inactive<extra></extra>"))
    fig.add_hline(y=test.inactive_90d.mean(), line=dict(color="#c2c2c2", dash="dash", width=1),
                  annotation_text="base rate", annotation_font=dict(size=11, color=INK_2))
    fig.update_layout(title="Hit rate: share of contacted customers who went inactive", height=330,
                      yaxis=dict(tickformat=".0%", range=[0, 1.05]))
    ui.chart(fig)
with c2:
    fig = go.Figure(go.Bar(x=bt.name, y=bt.share_of_value_at_risk_captured,
                           marker=dict(color=[METHOD_COLORS[s] for s in bt.strategy], cornerradius=4),
                           text=[f"{v:.0%}" for v in bt.share_of_value_at_risk_captured], textposition="outside",
                           customdata=bt.prior_quarterly_value_of_inactive_selected,
                           hovertemplate="%{x}: £%{customdata:,.0f} of prior quarterly spend<extra></extra>"))
    fig.update_layout(title="Share of at-risk spend reached", height=330, yaxis=dict(tickformat=".0%", range=[0, 1.05]))
    ui.chart(fig)
st.dataframe(bt[["name", "selected", "observed_inactive", "precision", "recall", "lift_vs_base_rate",
                 "share_of_value_at_risk_captured"]], hide_index=True, width="stretch", column_config={
    "name": "Strategy", "selected": "Contacted", "observed_inactive": "Observed inactive",
    "precision": st.column_config.NumberColumn("Hit rate", format="percent"),
    "recall": st.column_config.NumberColumn("Share of all inactive reached", format="percent"),
    "lift_vs_base_rate": st.column_config.NumberColumn("Lift vs base rate", format="%.2f×"),
    "share_of_value_at_risk_captured": st.column_config.NumberColumn("Share of at-risk spend", format="percent")})
best_p = bt.loc[bt.precision.idxmax()]
best_v = bt.loc[bt.share_of_value_at_risk_captured.idxmax()]
ui.callout(f"<b>Trade-off:</b> “{best_p['name']}” finds the most customers who go quiet ({best_p.precision:.0%} hit "
           f"rate), but many of them were small or already lapsed. “{best_v['name']}” reaches "
           f"{best_v.share_of_value_at_risk_captured:.0%} of the spend at risk, with a lower hit rate — more contacts "
           "go to customers who would have stayed anyway. Which is better depends on the offer's cost and on how "
           "persuadable each group is, which this data cannot measure. "
           "<i>At-risk spend</i> = a quarter of each inactive customer's prior-year gross spend.")

# ---------------------------------------------------------------- Part 2: simulation
ui.section("2 · What-if simulation (hypothetical)",
           f"Applies to the {len(cur):,} customers scored as of {meta['scoring_cutoff']}. Nothing below has been "
           "observed — it is arithmetic on your assumptions.")
ui.callout("⚠ <b>Hypothetical.</b> No retention campaign was run on this data. The response rate and retention "
           "uplift are <i>assumptions</i>; real values can only be measured with a controlled experiment "
           "(e.g. a randomised hold-out group). Model probabilities also run high in the test period (see "
           "Inactivity Prediction), which would make these estimates optimistic.", "warn")

with st.form("sim"):
    a1, a2, a3, a4 = st.columns(4)
    budget = a1.number_input("Campaign budget (£)", 0.0, 1_000_000.0, 5000.0, step=500.0)
    max_c = a1.number_input("Max customers (capacity)", 0, len(cur), min(1000, len(cur)), step=50)
    contact = a2.number_input("Contact cost per customer (£)", 0.0, 100.0, 2.0, step=0.5)
    offer = a2.number_input("Offer cost per redemption (£)", 0.0, 500.0, 15.0, step=1.0)
    resp = a3.slider("Offer redemption rate", 0.0, 1.0, 0.10, 0.01,
                     help="Share of contacted customers who use the offer (they all cost the offer amount).")
    uplift = a3.slider("Retention uplift", 0.0, 1.0, 0.10, 0.01,
                       help="Share of would-be-inactive targeted customers who stay active BECAUSE of the campaign.")
    margin = a4.slider("Contribution margin", 0.0, 1.0, 0.30, 0.01, help="Share of revenue kept after product costs.")
    strategy = a4.selectbox("Targeting strategy", list(STRATEGIES), index=3, format_func=lambda s: NAMES[s])
    st.form_submit_button("Run simulation", type="primary")

a = CampaignAssumptions(budget, contact, offer, resp, uplift, margin, int(max_c))
res, chosen = simulate(cur, strategy, a)
n = res.customers_contacted
limit = ("budget" if n < min(int(max_c), len(cur)) else "capacity") if n else "budget/capacity"
ui.kpi_row([
    ui.kpi_card("Customers contacted", ui.num(n), f"limited by {limit}", kind="sim", icon="users", tint="amber"),
    ui.kpi_card("Expected cost", ui.money(res.total_expected_cost),
                f"contact {ui.money(res.contact_cost)} + offers {ui.money(res.expected_offer_cost)}", kind="sim", icon="coins", tint="amber"),
    ui.kpi_card("Predicted inactive among targets", ui.num(res.predicted_inactive_among_targeted),
                "sum of model probabilities", kind="sim", icon="target", tint="amber"),
    ui.kpi_card("Simulated customers kept", f"{res.simulated_customers_retained:,.1f}",
                f"revenue {ui.money(res.simulated_revenue_retained)}", kind="sim", icon="repeat", tint="amber"),
    ui.kpi_card("Simulated net value", ui.money(res.simulated_net_value),
                f"ROI {res.simulated_roi:+.0%}" if res.simulated_roi is not None else "no cost", kind="sim", icon="revenue", tint="amber",
                help_text="margin × simulated revenue kept − expected cost"),
])
st.write("")
if n == 0:
    ui.empty_state("No customers can be contacted with these inputs (budget or capacity is zero).")

c3, c4 = st.columns([1, 1], gap="large")
with c3:
    comp = []
    for s in STRATEGIES:
        r, _ = simulate(cur, s, a)
        comp.append({"Strategy": NAMES[s], "Predicted inactive": r.predicted_inactive_among_targeted,
                     "Sim. revenue kept": r.simulated_revenue_retained, "Sim. net value": r.simulated_net_value})
    st.markdown("**Same assumptions, every strategy** (simulated)")
    st.dataframe(pd.DataFrame(comp), hide_index=True, width="stretch", column_config={
        "Predicted inactive": st.column_config.NumberColumn(format="%.0f"),
        "Sim. revenue kept": st.column_config.NumberColumn(format="£%.0f"),
        "Sim. net value": st.column_config.NumberColumn(format="£%.0f")})
    with st.expander("Formulas"):
        st.markdown(r"""
- contacted $n = \min(\text{capacity},\ \text{eligible},\ \lfloor \text{budget} / (c_{contact} + r \cdot c_{offer}) \rfloor)$
- expected cost $= n \cdot c_{contact} + n \cdot r \cdot c_{offer}$ (every redeemer costs the offer, even if they would have stayed)
- simulated customers kept $= \sum_i p_i \cdot u$ where $p_i$ = model probability, $u$ = retention uplift
- simulated revenue kept $= \sum_i p_i \cdot u \cdot v_i$, with $v_i$ = ¼ of the customer's last-12-month gross spend
- simulated net value $= m \cdot \text{revenue kept} - \text{cost}$, $m$ = contribution margin
""")
with c4:
    grid = sensitivity_grid(cur, strategy, a)
    z = grid.pivot(index="retention_uplift", columns="contribution_margin", values="net_value")
    lim = max(abs(z.to_numpy()).max(), 1)
    fig = go.Figure(go.Heatmap(
        z=z.to_numpy(), x=[f"{m:.0%}" for m in z.columns], y=[f"{u:.0%}" for u in z.index],
        text=[[ui.money(v) for v in row] for row in z.to_numpy()], texttemplate="%{text}", textfont=dict(size=11),
        colorscale=DIVERGING, zmid=0, zmin=-lim, zmax=lim, xgap=2, ygap=2, showscale=False,
        hovertemplate="Uplift %{y}, margin %{x}: net %{text}<extra></extra>"))
    fig.update_layout(title=f"Sensitivity of simulated net value ({NAMES[strategy]})", height=330,
                      xaxis=dict(title="Contribution margin", type="category"),
                      yaxis=dict(title="Retention uplift", type="category"))
    ui.chart(fig)
    st.caption("Red = simulated loss, blue = simulated gain, grey ≈ break-even. Other inputs held at the values above.")

if n:
    with st.expander(f"Target list ({n:,} customers, {NAMES[strategy]})"):
        show = chosen[["customer_id", "country", "p_inactive", "recency_days", "orders_365d", "gross_365d"]].copy()
        st.dataframe(show, hide_index=True, width="stretch", height=300, column_config={
            "p_inactive": st.column_config.NumberColumn("Predicted P(inactive)", format="percent"),
            "gross_365d": st.column_config.NumberColumn("Gross spend, last 365d", format="£%.0f")})
        st.download_button("Download target list (CSV)", show.to_csv(index=False).encode(), "target_list.csv", "text/csv")
ui.footer()
