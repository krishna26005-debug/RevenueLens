# Verification Report

Date: 2026-12-02. Machine: Windows 11, Python 3.11.9, 16 logical CPUs, Docker Desktop 29.9.3.
Every item below was actually executed; results are copied from the command output.

## 1. Data acquisition

| Check | Result |
|---|---|
| Download URL reachable | HTTP 200 from `archive.ics.uci.edu` |
| File is a real zip (not an error page) | Zip signature present; contains `online_retail_II.xlsx` |
| Zip SHA-256 | `572e3627…08e67bfb` (matches the value pinned in `config.py`) |
| Fresh download via the pipeline code into an empty `REVENUELENS_DATA_DIR` | Downloaded, checksum-validated, parsed; 1,044,848 rows, overlap 22,523, sale value £19,700,954.46 — identical to the main run |
| Licence | CC BY 4.0 (UCI page), DOI 10.24432/C5CG6D |

## 2. Pipeline (`python scripts/run_pipeline.py`) — exit code 0, 129.9 s

| Step | Result |
|---|---|
| prepare_data | 1,044,848 lines, 2009-12-01 07:45 → 2011-12-09 12:50 (first Excel parse ~3 min; later runs use the Parquet cache, 25 s) |
| build_warehouse | **18/18 reconciliation checks passed**; 10 tables built |
| train_model | Selected logistic regression on validation; test AP 0.7434 / baseline 0.6794 / gradient boosting 0.7311 |
| run_backtest, build_replay_feed (4,100 events), run_business_questions (7 queries), generate_results_report | all exit 0 |
| Determinism | Re-running produced identical test metrics |

## 3. Automated tests

`python -m pytest` → **79 passed**, 0 failed, 0 warnings (28 s). Breakdown in `docs/TESTING.md`.

## 4. Application

| Check | Result |
|---|---|
| Local start | `streamlit run app/app.py` → `/_stcore/health` returns `ok` |
| All 8 pages | Rendered in headless Chromium (Playwright), no exception elements; screenshots in `docs/screenshots/` |
| Visual review | Issues found and fixed: legacy `pages/` auto-discovery (renamed to `views/`), clipped header, misleading segment colours, numeric-coerced heatmap axes, truncated tables, invisible single-day bar |
| Filters / empty states | Tested in `tests/test_app.py` and by hand |
| Credentials | None required |

## 5. Live demo mode (historical replay — implemented and tested)

| Check | Result |
|---|---|
| Replay in the app | Start → 90 events ingested within seconds; KPIs, charts, ingestion log updated every 2 s (screenshot `docs/screenshots/live.png`) |
| Webhook path | `run_webhook.py` + `replay_producer.py --events 40 --duplicate-every 2`: 40 stored, 20 deliberate resends rejected as duplicates |
| Forged signature | HTTP 401 `missing or invalid signature`, logged as `rejected` |
| Receiver down | Producer retried with backoff 1, 2, 4, 8, 15 s then gave up with an error log |
| Restart / outage / duplicates | Covered by `tests/test_live.py` (checkpoint survives restart; failed pulls do not advance the checkpoint) |
| Real sandbox store | **Not connected** — no account/credentials. Shopify mapping tested with synthetic payloads only |

## 6. Docker

`docker build -t revenuelens:local .` succeeded (image 1.28 GB). `docker run -p 8502:8501` → health `ok`;
Overview, Inactivity Prediction and Live Event Replay rendered from the container (Playwright), live replay
streamed inside the container. The container was then stopped.

## 7. Performance (`reports/performance.json`)

App data 2.46 MB + artifacts 0.82 MB + replay feed 0.17 MB. Loading all app tables: 78 ms (+32 MB RSS).
Filter queries: 4–21 ms median; combined insights 80–113 ms. First page render (cold caches) 0.3–3.8 s,
re-render 0.05–0.28 s. Process RSS after rendering every page: 332 MB.

## 8. Not verified / remaining

- GitHub Actions CI **passed** on the first push to GitHub (https://github.com/krishna26005-debug/RevenueLens/actions/runs/46950822997).
- **Public deployment verified** at https://revenuelens-krishna.streamlit.app: all 8 pages rendered in headless Chromium with the expected figures (e.g. £18.98M net revenue, PR-AUC 0.743, 18/18 checks), no error boxes, and the live replay ingested 90 events.

- Mobile layout and non-Chromium browsers not checked.
