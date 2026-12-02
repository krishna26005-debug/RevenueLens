"""Methodology & Data Quality: how every number was produced."""
import os

import pandas as pd
import streamlit as st

from components import data, ui
from revenuelens.config import DATASET

dq = data.read_json("data_quality.json", folder="reports")
rc = data.read_json("reconciliation_checks.json", folder="reports")
meta = data.read_json("model_metadata.json")
from revenuelens.config import REPO_URL

repo = os.environ.get("REVENUELENS_REPO_URL") or REPO_URL

ui.page_header(
    "Methodology & data quality",
    "How every number on this site was produced",
    "Source, cleaning rules, metric definitions, model protocol, automated checks and known limitations.",
    ui.HIST_BADGES,
)

ui.section("Dataset")
ui.kpi_row([
    ui.kpi_card("Raw rows (2 worksheets)", ui.num(dq["raw_rows_total"]), f"{ui.num(dq['overlap_rows_removed'])} overlap rows removed",
                icon="chart", tint="blue"),
    ui.kpi_card("Rows analysed", ui.num(dq["clean_rows"]), "every row classified, none silently dropped", icon="shield", tint="aqua"),
    ui.kpi_card("Date range", f"{dq['date_min'][:10]} → {dq['date_max'][:10]}", "invoice timestamps", icon="clock", tint="violet"),
    ui.kpi_card("Orders · customers", f"{dq['unique_sale_invoices']:,} · {dq['unique_customers_with_sale']:,}",
                f"{dq['countries']} countries · {dq['unique_products_sold']:,} products", icon="orders", tint="orange"),
])
st.markdown(f"""
- **Source**: {DATASET.citation} [{DATASET.page_url}]({DATASET.page_url}) · DOI {DATASET.doi}
- **License**: {DATASET.license}. This app shows cleaned and aggregated derivatives of the data.
- **What it is**: all transactions of a UK-based, registered non-store online retailer selling gift-ware, many of
  whose customers are wholesalers. Amounts are in GBP.
- **Verified file**: SHA-256 `{dq['source']['workbook_sha256'][:16]}…` (full value in the data-quality report).
""")
for n in dq["combine_notes"]:
    ui.callout("ⓘ " + n)

ui.section("Cleaning: every row gets exactly one category",
           "Rules are applied in this order; the first match wins, so no row is counted twice.")
cats = pd.DataFrame([{"Category": k, "Rule": dq["category_descriptions"][k], "Rows": v["rows"], "Value (£)": v["value"],
                      "Without customer ID": v["rows_without_customer"]} for k, v in dq["line_categories"].items()])
st.dataframe(cats, hide_index=True, width="stretch", column_config={
    "Value (£)": st.column_config.NumberColumn(format="£%.0f")})
rev = dq["revenue"]
rep = dq["exact_repeat_rows"]
st.markdown(f"""
- **Revenue** uses only `sale` lines (gross £{rev['gross_sales']:,.0f}) minus `return` lines (£{rev['returns']:,.0f})
  → **net £{rev['net_revenue']:,.0f}**. Postage, fees, manual adjustments and bad-debt write-offs are excluded.
- **Missing customer IDs** ({rev['share_gross_without_customer_pct']}% of gross sales): kept in company revenue,
  excluded from cohorts, RFM and the model.
- **Exact repeated rows** ({rep['rows']:,} rows, {rep['sale_value_pct_of_gross']}% of gross sales): {rep['decision']}
- **Returns** are dated by credit-note date; they are not linked to the original sale.
- **Invoices** with more than one timestamp use the earliest; customers seen in more than one country use their
  most frequent country.
""")

ui.section("Automated reconciliation checks", "Run by the pipeline after every rebuild (SQL in `sql/checks/`).")
checks = pd.DataFrame(rc["checks"])
n_pass = int(checks.passed.sum())
ui.callout(f"{'✔' if n_pass == len(checks) else '✖'} <b>{n_pass} of {len(checks)} checks passed</b> on the last build "
           f"(data ends {rc['data_end']}).", "ok" if n_pass == len(checks) else "danger")
with st.expander("All checks"):
    st.dataframe(checks[["name", "passed", "failing_rows"]], hide_index=True, width="stretch")

ui.section("Metric definitions")
st.markdown("""
| Metric | Definition |
|---|---|
| Gross sales | Σ quantity × unit price, merchandise sale lines |
| Returns | Σ value of merchandise lines on cancellation invoices (positive number) |
| Net revenue | Gross sales − returns |
| Order | Invoice with ≥1 merchandise sale line |
| AOV | Gross sales ÷ orders |
| Active customer | Customer ID with ≥1 order in the period |
| Repeat customer rate | Active customers with ≥2 orders in the period ÷ active customers |
| Cohort | Month of a customer's first observed order |
| Retention (month k) | Share of a cohort with ≥1 order in calendar month cohort + k (period activity, not continuous) |
| RFM | Recency (days since last order), Frequency (orders), Monetary (net spend), scored 1–5 with tie-safe ranks |
| Inactive (90d) | No order in the 90 days after a cutoff date |
""")

ui.section("Model protocol")
sp = meta["split"]
st.markdown(f"""
- Monthly customer snapshots; features use data **strictly before** the cutoff, the label the following
  {meta['horizon_days']} days. Eligible: identified customers with an order in the prior
  {meta['eligibility_lookback_days']} days.
- Chronological split — train {sp['train'][0]}→{sp['train'][-1]}, validation {sp['validation'][0]}→{sp['validation'][-1]},
  test {sp['test']}. Each period's label windows close before the next period starts.
- Candidates: recency baseline, logistic regression, gradient boosting; hyperparameters and model family chosen on
  validation average precision only. Final model refitted on train+validation and evaluated once on test.
- Full results: `reports/MODEL_EVALUATION.md`.
""")

ui.section("Limitations")
st.markdown("""
- One retailer, two years, mostly wholesale customers: findings may not transfer to consumer retail.
- History starts Dec 2009 (left-censored): Dec 2009 "new" customers include existing ones.
- December 2011 has 9 days of data and is marked partial wherever it appears.
- Patterns are observational: segment and feature differences are associations, not causes.
- The campaign simulator is hypothetical; uplift and response rates are user assumptions, not measured effects.
- The Live Demo replays 2011 transactions; it is not connected to a real store.
""")

ui.section("Artifacts")
st.markdown(f"""
- Data prepared: {dq['generated_at_utc']} UTC · Model trained: {meta['trained_at_utc']} UTC
- Library versions at training: {', '.join(f'{k} {v}' for k, v in meta['versions'].items())}
""" + (f"- Source code: [{repo}]({repo})\n" if repo else "- Source code: see the project README for the repository link.\n")
    + "- Documentation: `README.md`, `docs/METHODOLOGY.md`, `docs/ARCHITECTURE.md`, `reports/`")
ui.footer()
