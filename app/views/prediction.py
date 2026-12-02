"""Inactivity Prediction: target, honest evaluation vs baseline, explanations."""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components import data, ui
from components.theme import AQUA, BLUE, INK_2, METHOD_COLORS, STATUS
from revenuelens.models.explain import local_explanation
from revenuelens.models.features import FEATURE_DEFINITIONS, FEATURES, coerce_features

meta = data.read_json("model_metadata.json")
ev = data.read_json("evaluation.json")
imp = data.read_json("feature_importance.json")
labels = meta["labels"]
sel = meta["selected_model"]
t = ev["test"]["metrics"]
base = "recency_baseline"

ui.page_header(
    "Inactivity prediction",
    "Which customers are likely to stop ordering?",
    f"Target: for a customer who ordered in the past {meta['eligibility_lookback_days']} days, will they place "
    f"<b>no order in the next {meta['horizon_days']} days</b>? Inactivity is a proxy for churn risk — a quiet "
    "customer may still return later.",
    [("Model predictions", "sim"), ("Evaluated on a held-out period", "hist"),
     (f"Selected model: {meta['selected_label']}", "")],
)

ui.section("Honest evaluation on an untouched period",
           f"Model chosen on validation data only, then tested once on the {meta['split']['test']} cutoff "
           f"({t[sel]['n']:,} customers, {ui.pct(t[sel]['positive_rate'])} became inactive).")
d_ap = t[sel]["average_precision"] - t[base]["average_precision"]
p20, b20 = t[sel]["at_capacity"]["top_20pct"], t[base]["at_capacity"]["top_20pct"]
ui.kpi_row([
    ui.kpi_card("Average precision (PR-AUC)", f"{t[sel]['average_precision']:.3f}",
                f"Recency baseline {t[base]['average_precision']:.3f} ({d_ap:+.3f})",
                "Area under the precision-recall curve for the 'inactive' class. Random ranking ≈ the base rate.",
                icon="target", tint="blue"),
    ui.kpi_card("ROC-AUC", f"{t[sel]['roc_auc']:.3f}", f"Baseline {t[base]['roc_auc']:.3f}",
                "Probability that a random inactive customer is ranked above a random active one.", icon="chart", tint="violet"),
    ui.kpi_card("Precision in top 20%", ui.pct(p20["precision"]),
                f"Baseline {ui.pct(b20['precision'])} · base rate {ui.pct(t[sel]['positive_rate'])}",
                f"Of the {p20['k']:,} highest-scored customers, the share who actually became inactive.",
                icon="shield", tint="aqua"),
    ui.kpi_card("Recall in top 20%", ui.pct(p20["recall"]), f"Baseline {ui.pct(b20['recall'])}",
                "Share of all customers who became inactive that fall in the top 20% of scores.", icon="users", tint="orange"),
])
st.write("")

c1, c2 = st.columns([3, 2], gap="large")
with c1:
    fig = go.Figure()
    for m in (base, "logistic_regression", "gradient_boosting"):
        cv = ev["test"]["curves"][m]["pr"]
        fig.add_trace(go.Scatter(x=cv["recall"], y=cv["precision"], mode="lines", name=labels[m],
                                 line=dict(color=METHOD_COLORS[m], width=2.5 if m == sel else 2,
                                           dash="dot" if m == base else "solid"),
                                 hovertemplate="Recall %{x:.0%} → precision %{y:.0%}<extra>" + labels[m] + "</extra>"))
    fig.add_hline(y=t[sel]["positive_rate"], line=dict(color="#c2c2c2", dash="dash", width=1),
                  annotation_text="base rate (random)", annotation_font=dict(color=INK_2, size=11))
    fig.update_layout(title="Precision–recall on the test period", height=360, xaxis_title="Recall",
                      yaxis_title="Precision", xaxis_tickformat=".0%", yaxis_tickformat=".0%", yaxis_range=[0.4, 1.02])
    ui.chart(fig)
with c2:
    rows = []
    for m in (base, "logistic_regression", "gradient_boosting"):
        r = t[m]
        rows.append({"Method": labels[m] + (" ✓" if m == sel else ""), "PR-AUC": r["average_precision"],
                     "ROC-AUC": r["roc_auc"],
                     "P@20%": r["at_capacity"]["top_20pct"]["precision"], "Brier": r.get("brier_score")})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", column_config={
        "PR-AUC": st.column_config.NumberColumn(format="%.3f"), "ROC-AUC": st.column_config.NumberColumn(format="%.3f"),
        "P@20%": st.column_config.NumberColumn(format="percent"),
        "Brier": st.column_config.NumberColumn(format="%.3f")})
    va = ev["validation"]["metrics"]
    st.caption(f"Validation PR-AUC (used for selection): baseline {va[base]['average_precision']:.3f}, "
               f"logistic {va['logistic_regression']['average_precision']:.3f}, gradient boosting "
               f"{va['gradient_boosting']['average_precision']:.3f}. The simpler logistic model was selected; "
               "gradient boosting did not add value.")
    cm = t[sel]["confusion_matrix"]
    ui.callout(f"<b>Confusion matrix</b> at the validation-chosen threshold {t[sel]['threshold']:.2f}: "
               f"TP {cm['tp']:,} · FP {cm['fp']:,} · FN {cm['fn']:,} · TN {cm['tn']:,}. Because most customers "
               "become inactive, a max-F1 threshold flags almost everyone — targeting a fixed top-k (above) is "
               "how the score is meant to be used.")

ui.section("Split design and calibration")
c3, c4 = st.columns(2, gap="large")
with c3:
    sp = meta["split"]
    tl = pd.DataFrame([
        {"Period": "Train", "Cutoffs": f"{sp['train'][0]} → {sp['train'][-1]}", "Rows": meta["rows"]["train"]},
        {"Period": "Validation", "Cutoffs": f"{sp['validation'][0]} → {sp['validation'][-1]}", "Rows": meta["rows"]["validation"]},
        {"Period": "Test", "Cutoffs": sp["test"], "Rows": meta["rows"]["test"]},
        {"Period": "Scoring (no label yet)", "Cutoffs": meta["scoring_cutoff"], "Rows": meta["scoring_rows"]},
    ])
    st.dataframe(tl, hide_index=True, width="stretch")
    st.markdown(
        "- Monthly snapshots: features use only orders **before** each cutoff; the label uses the next "
        f"{meta['horizon_days']} days.\n"
        "- Every label window closes before the next period begins, so no future information leaks into "
        "training or model selection.\n"
        "- Preprocessing (imputation, scaling) is fitted inside the pipeline on training rows only.\n"
        "- The final model was refitted on train + validation, then scored once on the test cutoff.")
with c4:
    cal = t[sel]["calibration"]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[0, 1], y=[0, 1], mode="lines", name="Perfect calibration",
                             line=dict(color="#c2c2c2", dash="dash", width=1), hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=cal["mean_predicted"], y=cal["observed_rate"], mode="lines+markers",
                             name=labels[sel], line=dict(color=BLUE, width=2), marker=dict(size=8),
                             hovertemplate="Predicted %{x:.0%} → observed %{y:.0%}<extra></extra>"))
    fig.update_layout(title="Calibration on the test period (deciles)", height=330, xaxis_title="Mean predicted",
                      yaxis_title="Observed inactive rate", xaxis_tickformat=".0%", yaxis_tickformat=".0%")
    ui.chart(fig)
    ui.callout("Probabilities run <b>higher</b> than observed in the test period: September precedes this "
               "retailer's peak season, when fewer customers go quiet than in the training months. Treat "
               "probabilities as approximate; rankings are more reliable.", "warn")

ui.section("What drives the score", "Global importance — this describes the model, not cause and effect.")
c5, c6 = st.columns(2, gap="large")
with c5:
    pi = pd.DataFrame(imp["permutation_importance"]).head(10)
    fig = go.Figure(go.Bar(y=pi.feature, x=pi.importance_mean, orientation="h",
                           error_x=dict(type="data", array=pi.importance_std, color="#999", thickness=1),
                           marker=dict(color=BLUE, cornerradius=3),
                           customdata=[FEATURE_DEFINITIONS[f] for f in pi.feature],
                           hovertemplate="<b>%{y}</b><br>%{customdata}<br>AP drop %{x:.4f}<extra></extra>"))
    fig.update_layout(title="Permutation importance (validation PR-AUC drop)", height=380,
                      yaxis_autorange="reversed")
    ui.chart(fig)
with c6:
    co = pd.DataFrame(imp["logistic_coefficients"])
    co = co[~co.feature.str.startswith("missingindicator")].head(10)
    fig = go.Figure(go.Bar(y=co.feature, x=co.coefficient, orientation="h",
                           marker=dict(color=[STATUS["critical"] if v > 0 else BLUE for v in co.coefficient],
                                       cornerradius=3),
                           hovertemplate="<b>%{y}</b>: %{x:+.3f}<extra></extra>"))
    fig.update_layout(title="Logistic coefficients (standardised)", height=380, yaxis_autorange="reversed",
                      xaxis_title="← lowers inactivity score · raises →")
    ui.chart(fig)
st.caption("Recent order counts, purchase regularity and spend overlap with each other and with recency, so "
           "importance is shared between correlated features.")

ui.section("Customer lookup", f"Scores as of {meta['scoring_cutoff']} (the day after the data ends). "
           "No outcome exists for these — they are predictions only.")
cur = data.read_parquet("predictions_current.parquet")
cur = cur.sort_values("p_inactive", ascending=False).reset_index(drop=True)
mode = st.radio("Pick a customer", ["Highest risk", "Lowest risk", "By ID"], horizontal=True)
if mode == "By ID":
    cid = st.selectbox("Customer ID", sorted(cur.customer_id))
elif mode == "Highest risk":
    cid = st.selectbox("Customer ID (top 50 by risk)", cur.customer_id.head(50).tolist())
else:
    cid = st.selectbox("Customer ID (50 lowest risk)", cur.customer_id.tail(50).tolist()[::-1])
row = cur[cur.customer_id == cid]
if row.empty:
    ui.empty_state("Customer not found.")
else:
    r = row.iloc[0]
    p = float(r.p_inactive)
    band, color = (("High", STATUS["critical"]) if p >= 0.7 else ("Medium", STATUS["serious"]) if p >= 0.4
                   else ("Low", STATUS["good"]))
    a, b = st.columns([1, 2], gap="large")
    with a:
        ui.kpi_row([ui.kpi_card("Predicted inactivity probability", ui.pct(p, 0),
                                f"Risk band: {band} · rank {int(row.index[0]) + 1:,} of {len(cur):,}")])
        st.markdown(f'<span class="rl-status"><span class="rl-dot" style="background:{color}"></span>{band} risk</span>',
                    unsafe_allow_html=True)
        st.dataframe(pd.DataFrame({"Feature": FEATURES, "Value": [r[f] for f in FEATURES]}).head(12),
                     hide_index=True, width="stretch", height=300,
                     column_config={"Value": st.column_config.NumberColumn(format="%.1f")})
    with b:
        ref = pd.Series(meta["reference_values"])
        expl = local_explanation(data.model(), coerce_features(row)[FEATURES], ref).head(8)
        fig = go.Figure(go.Bar(
            y=expl.feature, x=expl.effect_on_probability, orientation="h",
            marker=dict(color=[STATUS["critical"] if v > 0 else BLUE for v in expl.effect_on_probability], cornerradius=3),
            customdata=expl[["customer_value", "reference_value"]].to_numpy(),
            hovertemplate="<b>%{y}</b><br>This customer: %{customdata[0]:,.1f}<br>Typical customer: "
                          "%{customdata[1]:,.1f}<br>Effect: %{x:+.1%}<extra></extra>"))
        fig.update_layout(title="Why this score? (vs. a typical customer)", height=330, yaxis_autorange="reversed",
                          xaxis_tickformat="+.0%", xaxis_title="← lowers predicted risk · raises →")
        ui.chart(fig)
        st.caption("Each bar: how much the probability changes when this feature takes the customer's value instead "
                   "of the training median, holding the rest fixed. It explains the model's arithmetic, not why the "
                   "customer behaves this way; correlated features can offset each other.")

with st.expander("Features, limitations and model card"):
    st.markdown("\n".join(f"- `{k}` — {v}" for k, v in meta["features"].items()))
    st.markdown(f"""
**Limitations**
- Single untouched test cutoff ({meta['split']['test']}); performance in other seasons may differ.
- History is left-censored at Dec 2009; tenure is a lower bound for older customers.
- Customers without an ID cannot be scored.
- Trained on one UK online wholesaler; not validated on any other business (including the Live Demo stream).
- Hyperparameters: `{meta['best_params'][sel]}`. Trained {meta['trained_at_utc']} with scikit-learn
  {meta['versions']['sklearn']}.
""")
ui.footer()
