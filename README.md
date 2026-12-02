# RevenueLens — Customer Retention & Revenue Decision Platform

**An end-to-end analytics product that turns two years of real retail transactions into retention
decisions: KPIs, cohorts, RFM segments, a validated inactivity model, and a campaign planner.**

> **Author:** Krishna Singh · **Source:** https://github.com/krishna26005-debug/RevenueLens
> **Live demo:** **https://revenuelens-krishna.streamlit.app** (Streamlit Community Cloud)
> Data is **historical** (UCI Online Retail II, Dec 2009 – Dec 2011); nothing on the site is live business data.

![Executive overview](docs/screenshots/overview.png)

## The business problem

An online gift wholesaler has 5,852 identified customers. A quarter of them generate about 70% of revenue,
28% order only once, and many regulars quietly stop ordering. With a limited retention budget the team
needs to know: **who matters, who is slipping away, and is a model any better than a simple rule for
choosing whom to contact?**

RevenueLens answers this in four steps: *understand* (KPIs, revenue drivers) → *segment* (cohorts, RFM) →
*predict* (90-day inactivity, tested on a later period) → *decide* (backtest targeting rules on real outcomes,
then simulate a campaign under explicit assumptions).

## Key results (all produced by the pipeline — see [`reports/PROJECT_RESULTS.md`](reports/PROJECT_RESULTS.md))

| | |
|---|---|
| Data processed | **1,044,848** transaction lines · 39,516 orders · 5,852 customers · 43 countries |
| Net revenue analysed | **£18.98M** (gross £19.70M − returns £0.72M) — reconciled by 18 automated SQL checks |
| Revenue concentration | **Champions** (23.6% of customers) generate **69.3%** of net revenue |
| Retention | 21.0% of a new cohort orders again the next month; 18.4% in month 12 (seasonal return) |
| Inactivity model (untouched Sep-2011 test, 4,324 customers) | PR-AUC **0.743** vs **0.679** for a recency rule; precision in top 20% **77.9%** vs 71.6% |
| Targeting trade-off (observed, 500 contacts) | Model finds the most soon-inactive customers (81% hit rate) but only 4% of at-risk spend; risk × value reaches 40% of at-risk spend |
| Quality | 79 automated tests · Docker image verified · reproducible one-command pipeline |

## What you can do in the app

| Page | What it shows |
|---|---|
| **Executive Overview** | KPI cards, monthly revenue and customers, segment revenue share, auto-generated insights — all filterable by period and country |
| **Customer Retention** | Cohort heatmap (% or counts) with incomplete periods marked, average retention curve |
| **Customer Segments** | RFM distribution, revenue contribution, R×F grid, segment explorer with CSV export |
| **Revenue Drivers** | Countries, top products, Pareto concentration, one-time vs repeat customers, AOV trend |
| **Inactivity Prediction** | Target definition, test metrics vs baseline, PR curve, calibration, global and per-customer explanations |
| **Campaign Simulator** | Part 1: backtest of 4 targeting rules on observed outcomes. Part 2: what-if budget simulator with formulas and sensitivity grid |
| **Live Event Replay** | Real 2011 events replayed into a separate event store; status, deduplication, outage simulation |
| **Methodology & Data Quality** | Source, cleaning rules, checks, definitions, limitations |

| | |
|---|---|
| ![Retention](docs/screenshots/retention.png) | ![Prediction](docs/screenshots/prediction.png) |
| ![Campaign](docs/screenshots/campaign.png) | ![Live replay](docs/screenshots/live.png) |

## Business questions answered

1. How are sales, orders, customers and repeat purchases changing? → Overview
2. Which customers contribute most revenue? → Segments, [SQL Q2](reports/SQL_BUSINESS_QUESTIONS.md)
3. Which cohorts return over time? → Retention
4. Which segments are most valuable, and which have gone quiet? → Segments, SQL Q6
5. Which customers are likely to place no order in the next 90 days? → Inactivity Prediction
6. Does a model beat simpler targeting? → Prediction + Campaign backtest
7. How should a limited budget be prioritised, and what drives the estimate? → Campaign Simulator

## Architecture

```
UCI workbook ─► prepare_data.py ─► clean Parquet ─► DuckDB SQL models (sql/models) ─► 18 checks
     (checksum, overlap check,        (every line           │
      line classification)            classified)           ├─► app tables (Parquet, ~2.5 MB)
                                                            └─► customer snapshots ─► train_model.py
                                                                   ─► model + evaluation + scores
Streamlit app ◄── reads only committed artifacts (no training, no downloads at runtime)
Live demo: replay feed ─► replay controller / signed webhook ─► SQLite event store ─► live page
```

Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · Methodology: [docs/METHODOLOGY.md](docs/METHODOLOGY.md)
· Tables: [docs/DATA_DICTIONARY.md](docs/DATA_DICTIONARY.md)

**Tech stack:** Python 3.11 · SQL (DuckDB) · pandas · NumPy · scikit-learn · Streamlit · Plotly · SQLite ·
pytest · Playwright (screenshots) · Docker · GitHub Actions.

## Dataset

[UCI Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii) — all transactions of a UK
online gift-ware retailer (many customers are wholesalers), **2009-12-01 to 2011-12-09**, 1,067,371 raw rows
in two worksheets. Licence **CC BY 4.0**; citation: Chen, D. (2012). *Online Retail II* [Dataset]. UCI Machine
Learning Repository. https://doi.org/10.24432/C5CG6D. This repository contains cleaned and aggregated
derivatives; the raw file is downloaded and checksum-verified by the pipeline.

## KPI definitions

| KPI | Definition |
|---|---|
| Gross sales | Σ quantity × price over merchandise sale lines (non-cancelled, qty > 0, price > 0) |
| Returns | Value of merchandise lines on cancellation ("C") invoices, dated by credit-note date |
| Net revenue | Gross sales − returns (postage, fees, adjustments excluded) |
| Order / AOV | Invoice with ≥1 sale line / gross sales ÷ orders |
| Repeat customer rate | Active customers with ≥2 orders in the period ÷ active customers |
| Cohort retention (month k) | Share of a first-order cohort ordering in calendar month k (period activity) |

## Data preparation (summary)

- The two worksheets overlap for 2010-12-01..09; the 22,523 overlapping rows were **verified identical** and kept once.
- Every line gets exactly one category (sale, return, non-merchandise, stock adjustment, zero price, bad-debt
  adjustment) — nothing silently dropped, nothing double counted.
- 11,812 exact repeated rows (0.29% of sales) are kept and flagged: without a line number they could be
  legitimate repeated scans.
- Lines without a customer ID (13.1% of gross sales) count toward revenue but not customer analytics.
- Full report: [reports/DATA_QUALITY_REPORT.md](reports/DATA_QUALITY_REPORT.md).

## Customer analytics

- **Cohorts** by first observed order month; denominators are cohort sizes; unobservable cells are blank, not 0%.
- **RFM** scored 1–5 with tie-safe ranking (`RANK`, not `NTILE`), mapped to 8 business segments.
- Seven documented SQL business questions with recorded output: [reports/SQL_BUSINESS_QUESTIONS.md](reports/SQL_BUSINESS_QUESTIONS.md).

## Model

- **Target:** no order in the 90 days after a monthly cutoff, for customers active in the prior year.
- **Leakage controls:** point-in-time SQL features; chronological train (2010-03..12) / validation (2011-03..06)
  / test (2011-09) with non-overlapping label windows; preprocessing inside sklearn pipelines; selection on
  validation only; one final test evaluation.
- **Compared:** recency rule, logistic regression, gradient boosting. Logistic regression was selected;
  gradient boosting did not add value.
- **Test results:** see table below and [reports/MODEL_EVALUATION.md](reports/MODEL_EVALUATION.md).

| Method (test, 4,324 customers, 50.5% inactive) | PR-AUC | ROC-AUC | Precision @ top 20% |
|---|---:|---:|---:|
| Recency baseline | 0.679 | 0.708 | 71.6% |
| **Logistic regression (selected)** | **0.743** | **0.769** | **77.9%** |
| Gradient boosting | 0.731 | 0.770 | 77.1% |

Probabilities overstate inactivity in the test month by about 6.6 points (seasonal shift), so the app
treats them as approximate. Feature importance is descriptive, not causal.

## Campaign simulation assumptions

The backtest uses **observed** outcomes. The simulator is **hypothetical**: contacted = min(capacity, budget ÷
(contact cost + redemption rate × offer cost)); simulated revenue kept = Σ p(inactive) × retention uplift ×
quarterly spend; net value = margin × revenue − cost. Uplift, redemption rate and margin are user assumptions;
no campaign was run, and a real estimate would require a randomised hold-out test.

## Live demo mode

Implemented: **historical event replay** — 4,100 real Nov–Dec 2011 orders/returns (customer IDs replaced by
salted hashes) streamed into a separate SQLite store, with idempotent ingestion (event_id primary key),
retry-safe checkpoints, restart recovery, outage simulation and a status panel. A signed webhook receiver and
HTTP producer are included and tested locally. **No real e-commerce sandbox was connected** (no credentials);
instructions are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#connecting-a-real-e-commerce-sandbox-later-optional).

## Testing

79 pytest tests (data prep, SQL, model leakage guards, simulator, live ingestion, artifacts, every app page) —
all passing. Synthetic fixtures are used for unit tests and labelled as such. The GitHub Actions workflow
(tests + headless app boot + Docker health check) **passed on GitHub** ([run](https://github.com/krishna26005-debug/RevenueLens/actions/runs/46950822997)).
See [docs/TESTING.md](docs/TESTING.md) and [reports/VERIFICATION_REPORT.md](reports/VERIFICATION_REPORT.md).

## Run it locally (Windows PowerShell)

```powershell
git clone https://github.com/krishna26005-debug/RevenueLens.git
cd RevenueLens
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app/app.py                 # http://localhost:8501
```

macOS/Linux: `python3.11 -m venv .venv && source .venv/bin/activate`, then the same commands.

**Rebuild everything from the raw data** (downloads 45 MB, ~5 minutes the first time):

```powershell
pip install -r requirements-dev.txt
python scripts/run_pipeline.py
python -m pytest
```

**Docker:**

```powershell
docker build -t revenuelens .
docker run --rm -p 8501:8501 revenuelens
```

## Deployment

Deployed on Streamlit Community Cloud at https://revenuelens-krishna.streamlit.app (entry point `app/app.py`, Python 3.11, no secrets).
Step-by-step guide, verification checklist and troubleshooting: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Limitations

- One retailer, mostly wholesale buyers; two years of history, left-censored at Dec 2009.
- December 2011 contains 9 days (marked partial everywhere).
- Returns are not linked to the original sale.
- A single test cutoff in a seasonal month; probabilities drift with season.
- All findings are observational; the simulator does not measure real campaign effects.

## Future improvements

- Evaluate on several rolling test cutoffs and recalibrate probabilities by season.
- Survival / time-to-next-order model; customer lifetime value.
- Uplift modelling once a randomised campaign provides treatment data.
- Connect the webhook receiver to a real sandbox store and validate any model there separately.

## Project documents

[Architecture](docs/ARCHITECTURE.md) · [Methodology](docs/METHODOLOGY.md) · [Data dictionary](docs/DATA_DICTIONARY.md) ·
[Testing](docs/TESTING.md) · [Deployment](docs/DEPLOYMENT.md) · [Results](reports/PROJECT_RESULTS.md) ·
[Model evaluation](reports/MODEL_EVALUATION.md) · [Data quality](reports/DATA_QUALITY_REPORT.md) ·
[Verification](reports/VERIFICATION_REPORT.md)

## Licence and attribution

Code: MIT (see `LICENSE`). Data: UCI Online Retail II by Daqing Chen, CC BY 4.0 — cleaned and aggregated for
this project; no endorsement by the dataset authors is implied.
