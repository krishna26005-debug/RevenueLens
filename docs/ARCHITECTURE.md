# Architecture

## Purpose and users

**Intended user:** a retention / CRM manager or commercial analyst at an online retailer who must decide
where a limited retention budget goes. **Secondary user:** a recruiter or interviewer evaluating the analysis.

**Business problem:** most revenue comes from a minority of repeat customers, many customers buy once, and
the retailer does not know which active customers are about to go quiet. RevenueLens answers:

1. How are sales, orders, customers and repeat purchases changing?
2. Which customers and segments contribute most observed revenue?
3. Which acquisition cohorts come back, and when?
4. Which customers have become less active, and which are likely to place no order in the next 90 days?
5. How does model targeting compare with simpler rules on real past outcomes?
6. Under stated assumptions, what would a campaign cost and return?

## Data flow

```
UCI Online Retail II (.xlsx, 2 worksheets)
   │  scripts/prepare_data.py   — download, checksum, parse, verify sheet overlap,
   │                               normalise types, classify every line (one category each)
   ▼
data/processed/transactions_clean.parquet  +  reports/DATA_QUALITY_REPORT.md
   │  scripts/build_warehouse.py — runs sql/models/*.sql in DuckDB, then sql/checks/
   ▼
DuckDB warehouse: stg_transactions → fct_sale_lines → fct_orders / fct_returns → dim_customers
                  → monthly_kpis, cohort_retention, customer_rfm, product_monthly, customer_snapshots
   │                              18 reconciliation checks (fail the build if any fails)
   ├──► data/processed/app/*.parquet   (small exported tables the dashboard reads; committed)
   │
   │  scripts/train_model.py     — chronological split, baseline vs logistic vs gradient boosting,
   │                               selection on validation, one-time test evaluation
   ▼
artifacts/ model.joblib, model_metadata.json, evaluation.json, feature_importance.json,
           predictions_test.parquet (held-out outcomes), predictions_current.parquet (latest scores)
   │  scripts/run_backtest.py   — observed outcomes of 4 targeting rules on the test cutoff
   ▼
artifacts/campaign_backtest.json
   │
   ▼
Streamlit app (app/app.py) ── reads only the committed files above; never trains or downloads
   ├─ Analyse: Executive Overview · Customer Retention · Customer Segments · Revenue Drivers
   ├─ Decide:  Inactivity Prediction · Campaign Simulator (observed backtest + hypothetical what-if)
   ├─ Live demo: Live Event Replay (separate SQLite event store)
   └─ About:  Methodology & Data Quality
```

Live demo path (kept separate from the historical analytics):

```
data/replay/replay_events.parquet (real Nov–Dec 2011 orders/returns, pseudonymised)
   │ ReplayController.tick()  — advances a historical clock, pulls due events after the checkpoint
   │   or scripts/replay_producer.py ──HTTP POST (HMAC-signed)──► scripts/run_webhook.py
   ▼
SQLite event store per stream (event_id PRIMARY KEY, INSERT OR IGNORE, ingestion log, state)
   ▼
Live Event Replay page (st.fragment re-runs every 2 s)
```

## Components

| Layer | Location | Notes |
|---|---|---|
| Configuration | `src/revenuelens/config.py` | Paths from repo root; env overrides `REVENUELENS_DATA_DIR`, `REVENUELENS_LIVE_DIR`, `REVENUELENS_REPO_URL` |
| Acquisition & cleaning | `src/revenuelens/data/` | Checksum validation, sheet-overlap verification, line classification, quality profile |
| SQL models | `sql/models/01..10_*.sql` | CTEs, window functions (`row_number`, `lead`, `rank`, `ntile`), `FILTER`, date arithmetic, `LATERAL` |
| SQL checks | `sql/checks/reconciliation_checks.sql` | Each check returns rows only on failure |
| Business SQL | `sql/business_questions.sql` | 7 documented questions → `reports/SQL_BUSINESS_QUESTIONS.md` |
| Analytics API | `src/revenuelens/analytics/queries.py` | Filter-aware parameterised DuckDB queries used by every page |
| Modelling | `src/revenuelens/models/` | Features, sklearn pipelines, training protocol, metrics, explanations |
| Simulation | `src/revenuelens/simulation/campaign.py` | Targeting strategies, backtest (observed), simulate (hypothetical) |
| Live demo | `src/revenuelens/live/` | Event schema, SQLite store, replay controller, signed webhook |
| UI | `app/` | `app.py` (navigation, error boundary), `views/` (pages), `components/` (theme, cached data, UI kit) |

## Design decisions

- **DuckDB, not a database server.** The data fits in memory (1.04 M lines); DuckDB gives full SQL with
  zero infrastructure and runs identically on a laptop, in CI, and on Streamlit Community Cloud.
- **dbt not used.** Ten ordered SQL files plus a small Python runner keep the dependency footprint and
  deployment simple; the companion DataSentinel project already demonstrates dbt.
- **Pre-computed artifacts.** The app ships ~3.3 MB of Parquet/JSON/joblib files. Visitors never trigger
  downloads or training; cold start only loads these files.
- **Classify, don't delete.** Every raw line receives exactly one `line_category`, so exclusions are explicit
  and reconcile to the raw row count.
- **SQLite for the live store.** File-backed (survives restarts), WAL mode allows a writer and readers
  concurrently, and it needs no service. Each visitor gets an isolated stream named in the URL.
- **No SHAP.** Global explanations use permutation importance and logistic coefficients; local explanations
  use reference substitution. This avoids a heavy dependency and works with any sklearn model.

## Deployment architecture

Streamlit Community Cloud (or the Docker image) runs `app/app.py` with `requirements.txt`. All inputs are
in the repository; nothing requires secrets. Live-demo stores go to a writable temp directory
(`REVENUELENS_LIVE_DIR`), and stale stores are deleted after 24 h. See `docs/DEPLOYMENT.md`.

## Acceptance criteria (and where they are verified)

| Criterion | Evidence |
|---|---|
| Pipeline reruns end to end from the raw file | `reports/VERIFICATION_REPORT.md` |
| Revenue reconciles across all layers | 18/18 checks in `reports/reconciliation_checks.json` |
| Model evaluated on an untouched later period, compared with a baseline | `reports/MODEL_EVALUATION.md` |
| Observed vs predicted vs simulated values are labelled separately | Campaign Simulator page; `tests/test_campaign.py` |
| Every page renders, filters/empty states don't crash | `tests/test_app.py` |
| Live events reach storage, duplicates/failures/restarts handled | `tests/test_live.py`, Live page screenshot |
