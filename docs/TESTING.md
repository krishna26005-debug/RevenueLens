# Testing

## How to run

```powershell
pip install -r requirements-dev.txt
python -m pytest            # 79 tests, ~30-45 s on a laptop
```

Unit tests use small **synthetic** fixtures (`tests/conftest.py`, clearly labelled) that mimic the dataset's
schema; no project result is computed from them. Artifact and app tests use the committed outputs built
from the real dataset, so CI never needs to download the 45 MB workbook or retrain.

## What is tested

| File | Tests | Covers |
|---|---:|---|
| `test_data_prep.py` | 16 | Schema validation; date and numeric parsing (invalid values rejected); customer-ID normalisation; missing values; worksheet-overlap removal only when identical (mismatch raises); mutually exclusive line categories; cancellations/returns; revenue arithmetic; exact repeats flagged not dropped; postage excluded; idempotent processing and atomic overwrite; invalid zip (HTML error page) detected |
| `test_sql_models.py` | 14 | All 18 reconciliation checks on a synthetic warehouse built with the real SQL; revenue reconciliation; order aggregation; join duplication; customer metrics; cohort assignment = first order; retention denominator; no cells after data end; RFM ties and ranges; snapshot features use only pre-cutoff data; label window; unobservable labels null; filtered app queries and empty states; clear error for missing app data |
| `test_model.py` | 10 | Chronological split with non-overlapping label windows; split guards; nullable-int coercion; preprocessing not refit on new data; **every model-selection score is computed on validation rows only** (spy on the metric); test rows all labelled and from the test cutoff; learnable synthetic signal is learned; saved model loads and predicts (1 row, many rows, empty → error); local explanation shape/direction; capacity metrics; baseline uses raw days |
| `test_campaign.py` | 9 | Budget, capacity and eligibility limits; zero budget / zero cost boundaries; invalid assumptions rejected; strategy ordering; seeded reproducibility; empty selections; backtest reports observed outcomes only; simulation cost and value formulas; sensitivity monotonic in uplift |
| `test_live.py` | 10 | Event validation; idempotent store; replay clock delivers due events to storage; outage → logged failure, checkpoint unchanged, recovery on retry; restart resumes without re-inserting; resent events rejected as duplicates; replay completes; HMAC signatures (custom + Shopify-format synthetic payload); real HTTP round trip incl. forged signature → 401 |
| `test_artifacts.py` | 8 | Metadata ↔ evaluation ↔ prediction files agree; split gaps; saved model reproduces saved test scores; metrics are test-period values; app tables reconcile with the data-quality report; backtest consistent; all reconciliation checks passed; replay feed pseudonymised |
| `test_app.py` | 12 | Every page renders without exceptions or error boxes; country filter; empty state; campaign with zero budget; live replay start writes state; no secrets required |

## Other verification performed (not in pytest)

| Check | Command | Result recorded in |
|---|---|---|
| Full pipeline from raw file | `python scripts/run_pipeline.py` | `reports/VERIFICATION_REPORT.md` |
| Fresh download into an empty data dir | `REVENUELENS_DATA_DIR=<empty>` + acquisition | `reports/VERIFICATION_REPORT.md` |
| Visual check of every page | `python scripts/capture_screenshots.py` (Playwright) | `docs/screenshots/` |
| Webhook + producer with retries/duplicates | `scripts/run_webhook.py`, `scripts/replay_producer.py` | `reports/VERIFICATION_REPORT.md` |
| Docker build/run/health | `docker build`, `docker run` | `reports/VERIFICATION_REPORT.md` |
| Performance | `python scripts/measure_performance.py` | `reports/performance.json` |

## CI

`.github/workflows/ci.yml` runs pytest, boots the app headless and checks `/_stcore/health`, then builds the
Docker image and checks the container's health endpoint. **Status: passed on GitHub Actions** on the first push
([run](https://github.com/krishna26005-debug/RevenueLens/actions/runs/46950822997)).

## Not covered

- Real browsers other than headless Chromium; mobile layouts were not checked.
- A real e-commerce sandbox (no account/credentials); the Shopify mapper is tested with synthetic payloads only.
- Load testing with many concurrent visitors.
