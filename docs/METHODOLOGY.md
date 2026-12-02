# Methodology

All figures quoted here are produced by the pipeline; see `reports/PROJECT_RESULTS.md` for the generated values.

## 1. Dataset

UCI Online Retail II (Chen, 2012), DOI 10.24432/C5CG6D, CC BY 4.0. All transactions of a UK-based online
gift-ware retailer (many customers are wholesalers) from **2009-12-01 07:45 to 2011-12-09 12:50**, in two
worksheets. The source was chosen because it has real invoice-level history over two years with customer IDs,
cancellations and countries — enough for cohorts, RFM and a time-based prediction target — and it is openly
licensed for redistribution of derived data.

## 2. Cleaning rules

| Decision | Rule | Why |
|---|---|---|
| Worksheet overlap | 2010-12-01..09 appears in both sheets (22,523 rows each). Verified identical as a multiset (`EXCEPT ALL` both ways = 0), then kept once. The code refuses to merge if overlapping rows differ. | Avoid double counting without guessing |
| Line categories | Each line gets exactly one category, first match wins: `bad_debt_adjustment` (invoice "A…"), `non_merchandise` (POST, DOT, C2, M, D, S, B, CRUK, BANK CHARGES, AMAZONFEE, ADJUST*, TEST*, gift_*), `return` ("C…" invoice, qty < 0), `stock_adjustment` (non-"C", qty < 0), `zero_price` (qty > 0, price ≤ 0), `sale` | Exclusions are explicit and cannot be double counted |
| Exact repeated rows | 11,812 rows identical to another row are **kept and flagged** (0.29% of gross sales) | No line-number field: repeated scans of the same item are plausible |
| Missing customer ID | 22.5% of rows, 13.1% of gross sales. Kept in company revenue; excluded from customer analysis | Revenue happened; the customer is unknown |
| Missing description | Filled with `(no description)` | Not used in calculations |
| Invoice timestamp | Earliest line timestamp (83 invoices span >1 minute) | One date per order |
| Customer country | Most frequent country on their orders (13 customers have >1) | One country per customer |

## 3. Metric definitions

- **Gross sales** = Σ quantity × unit price over `sale` lines. **Returns** = −Σ value of `return` lines
  (dated by credit-note date; not linked to the original sale). **Net revenue** = gross − returns.
- **Order** = invoice with ≥1 `sale` line. **AOV** = gross sales ÷ orders.
- **Active customer** = identified customer with ≥1 order in the period.
  **Repeat customer rate** = active customers with ≥2 orders in the period ÷ active customers.
- **Partial month**: December 2011 (9 days) is flagged everywhere it appears.

## 4. Cohorts

Cohort = calendar month of a customer's first observed order (global, not within the filter). Month-k
activity = share of the cohort with ≥1 order in calendar month cohort + k. This is **period activity**, not
continuous retention — customers can skip months. The denominator is always the cohort size. Cells after the
data ends are never generated (so never shown as 0%); December 2011 cells are marked partial. The Dec 2009
cohort is left-censored (it includes pre-existing customers) and is excluded from averages.

## 5. RFM segmentation

As of 2011-12-10 (the day after the data ends): Recency = days since last order, Frequency = number of orders,
Monetary = net spend. Score = `1 + floor(5 × (RANK − 1) / N)` ranking worst → best, so ties always share a
score and the lowest tie group (e.g. the 27.6% with one order) scores 1. Segments, first match wins:

| Segment | Rule |
|---|---|
| Champions | R ≥ 4 and F ≥ 4 |
| Loyal Customers | R ≥ 3 and F ≥ 3 |
| New Customers | R ≥ 4 and F = 1 |
| Promising | R ≥ 3 (remaining) |
| Cannot Lose Them | F ≥ 4 and M ≥ 4 (R ≤ 2) |
| At Risk | F ≥ 3 (R ≤ 2) |
| Hibernating | R = 2 |
| Lost | otherwise |

## 6. Inactivity prediction

**Target.** For an identified customer with ≥1 order in the 365 days before cutoff C: `inactive_90d = 1` if
they place no qualifying order in [C, C + 90 days). A proxy for churn risk, not proof of permanent churn.

**Snapshots.** Monthly cutoffs from 2010-03-01 to 2011-09-01 (the last with a full 90-day window) plus a
scoring cutoff 2011-12-10 with no label. Built in SQL (`10_customer_snapshots.sql`): features use only
orders/returns with timestamp < C; the label uses only [C, C+90). Customers appear in multiple monthly
snapshots — appropriate for a model re-run monthly; the split is by time, so no future rows enter training.

**Features (19).** Recency, tenure, order counts (30/90/prev-90/365 days, total), momentum (90-day change),
gross spend (90/365/total), net spend, AOV, average and latest inter-order gap, products per order, active
months, 365-day return ratio, UK flag. Full definitions: `artifacts/model_metadata.json`.

**Split.** Train cutoffs 2010-03-01..2010-12-01 (30,018 rows), validation 2011-03-01..2011-06-01 (17,221),
test 2011-09-01 (4,324). Each period's label windows close before the next period's first cutoff.

**Leakage controls.** Point-in-time SQL features; outcome columns kept out of the feature list; preprocessing
(median imputation with missing indicators, log transforms, scaling) inside sklearn Pipelines fitted only on
training rows; hyperparameters, model family and thresholds chosen on validation; the test cutoff is scored
once after refitting on train + validation. These are enforced by tests in `tests/test_model.py` and
`tests/test_sql_models.py`.

**Candidates.** (1) Recency baseline — rank by days since last order. (2) Logistic regression, C ∈ {1e-4 … 10}.
(3) HistGradientBoosting, 8-configuration grid. Selection metric: validation average precision.

**Result (test).** Logistic regression (C = 0.001) selected on validation (AP 0.835 vs 0.829 for gradient
boosting). Test AP 0.743 vs 0.679 for the recency baseline; precision in the top 20% 77.9% vs 71.6%;
gradient boosting 0.731 (no added value). Probabilities overstate inactivity by about 6.6 points on average in
the test period because September precedes the seasonal peak. See `reports/MODEL_EVALUATION.md`.

**Explanations.** Global: permutation importance on validation (model refitted on train), plus standardised
logistic coefficients. Local: reference substitution (the change in predicted probability when one feature is
replaced by its training median). Neither is causal.

## 7. Campaign targeting

**Backtest (observed).** On the test cutoff, four strategies select N customers: random (seed 42), recency,
model probability, and probability × quarterly value (¼ of last-year gross spend). Reported: hit rate
(precision), recall, lift, and share of "at-risk spend" reached, all from actual outcomes. At N = 500: model
81.0% hit rate but 4.0% of at-risk spend; risk × value 33.2% hit rate but 40.1% of at-risk spend.

**Simulation (hypothetical).** For the 2011-12-10 scores and user assumptions:

```
n           = min(capacity, eligible, floor(budget / (contact_cost + redemption_rate × offer_cost)))
cost        = n × contact_cost + n × redemption_rate × offer_cost
kept        = Σ p_i × uplift
revenue     = Σ p_i × uplift × quarterly_value_i
net value   = margin × revenue − cost
```

Uplift and redemption rate are assumptions; no campaign was run. A real estimate requires a randomised hold-out.

## 8. Live demo

Historical replay of real 2011 events with pseudonymised customers into a separate SQLite store; see
`docs/ARCHITECTURE.md`. The model is not applied to this stream.

## 9. Limitations

One retailer, mostly wholesale; two years; left-censored history; returns unlinked to sales; single test
cutoff in a seasonal period; customers without IDs excluded from customer analytics; all patterns are
observational.
