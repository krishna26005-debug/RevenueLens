# Deployment

**Current status:** deployment-ready, **not publicly deployed**. Publishing needs the owner's GitHub and
Streamlit Community Cloud accounts (no credentials were available to the build process). Follow the steps
below; they take about 10 minutes.

## What gets deployed

- Entry point: `app/app.py`
- Dependencies: `requirements.txt` (runtime only; the raw-data pipeline uses `requirements-dev.txt`)
- Data the app reads (all committed, ~3.4 MB): `data/processed/app/*.parquet`, `artifacts/*`,
  `data/replay/replay_events.parquet`, `reports/data_quality.json`, `reports/reconciliation_checks.json`
- No secrets, paid APIs, logins or uploads are required. The app never downloads the raw dataset or retrains.
- Redistribution: the dataset is CC BY 4.0, so cleaned/aggregated derivatives may be published with
  attribution (shown in the app footer and README). The raw 45 MB workbook is **not** committed (size);
  `python scripts/prepare_data.py` re-downloads and checksum-verifies it.

## 1. Run locally on Windows (PowerShell)

```powershell
cd path\to\RevenueLens
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
python -m pip install --upgrade pip
pip install -r requirements.txt
streamlit run app/app.py
```

Open http://localhost:8501.

## 2. Publish the repository on GitHub

1. Create an empty public repository on github.com (e.g. `revenuelens`) — no README/licence, to avoid conflicts.
2. In PowerShell from the project folder:

```powershell
git init -b main                        # skip if the folder is already a git repository
git add .
git status                              # check: no data/raw, no .venv, no *.sqlite3, no secrets
git commit -m "RevenueLens: customer retention & revenue decision platform"
git remote add origin https://github.com/krishna26005-debug/RevenueLens.git
git push -u origin main
```

3. Open the **Actions** tab and confirm the `CI` workflow passes (tests, headless app boot, Docker build).

## 3. Deploy on Streamlit Community Cloud (free)

1. Sign in at https://share.streamlit.io with GitHub.
2. **Create app → Deploy a public app from GitHub**.
3. Repository `krishna26005-debug/RevenueLens`, branch `main`, main file path **`app/app.py`**.
4. **Advanced settings → Python version 3.11.** No secrets are needed. The Methodology page already links to
   the repository; to point it elsewhere, set `REVENUELENS_REPO_URL` (top-level Streamlit secrets are also
   exposed as environment variables).
5. Choose a custom subdomain (e.g. `revenuelens`) and click **Deploy**. The first build installs packages
   (a few minutes).

## 4. Verify the deployed app

Open the public URL in a private/incognito window (no login) and check:

- [ ] Executive Overview shows net revenue **£18.98M**, 39,516 orders, 5,852 customers for the full period.
- [ ] Changing the country filter changes the KPIs; choosing a country with no orders in a short period shows
      the friendly empty-state message.
- [ ] Customer Retention heatmap renders, blank cells after Dec 2011.
- [ ] Inactivity Prediction shows test PR-AUC 0.743 vs baseline 0.679.
- [ ] Campaign Simulator: backtest table + a hypothetical simulation; set budget to 0 → no crash.
- [ ] Live Event Replay: press **Start replay**; events, revenue and the ingestion log update every ~2 s;
      the URL gains `?stream=…`; reloading that URL resumes the same stream.
- [ ] `https://<app-url>/_stcore/health` returns `ok`.

Then add the URL to the top of `README.md` ("Live demo") and to your CV/LinkedIn.

## 5. Updating the live app

Push to `main`; Community Cloud redeploys automatically. If you change data logic, regenerate the artifacts
locally first (`python scripts/run_pipeline.py`), run `python -m pytest`, and commit the updated
`data/processed/app`, `artifacts`, `reports` files.

## 6. Docker (any container host)

```powershell
docker build -t revenuelens .
docker run --rm -p 8501:8501 revenuelens
```

The image contains only runtime files and the committed artifacts, runs as a non-root user, and has a
health check on `/_stcore/health`. Suitable for Render, Fly.io, Railway, Azure Container Apps, etc. (set the
platform's port to 8501).

## 7. Hosting constraints considered

| Constraint | How it is handled |
|---|---|
| Repository/resource limits | App data is ~3.4 MB; RSS after visiting every page measured at ~332 MB locally |
| Cold start | No training or downloads at start; table load measured at ~80 ms, first page render ~3–4 s |
| Read-only / ephemeral filesystem | Live-demo SQLite files go to the system temp dir (`REVENUELENS_LIVE_DIR` to override); stale streams deleted after 24 h; losing them only resets the demo |
| Concurrency | Each visitor gets their own live stream; DuckDB queries use per-call cursors |
| Errors | Page errors are caught and logged; visitors see a short message (`showErrorDetails = "none"`) |
| Machine-specific paths | All paths derive from the repository root |

## 8. Common deployment errors

| Symptom | Fix |
|---|---|
| "RevenueLens could not find its pre-computed data" | `data/processed/app`, `artifacts` or `reports/*.json` were not committed. Check `.gitignore` was not edited, then commit them. |
| `ModuleNotFoundError: revenuelens` | Main file path must be `app/app.py` (it adds `src/` to the path). |
| Build fails on a package version | Select Python 3.11 in Advanced settings; versions are pinned to ranges in `requirements.txt`. |
| Live demo shows no events | Press **Start replay**; check "Simulate outage" is off. |
| App sleeps after inactivity | Community Cloud hibernates idle apps; the first visitor wakes it (about 30 s). |

## Connecting a real e-commerce sandbox later (optional)

The replay mode is implemented and tested. A webhook receiver for real sandbox events also exists but has
**not** been connected to a real store. To try it with a Shopify development store:

1. Create a Shopify Partner account and a development store; add test products and place test orders.
2. Run the receiver where Shopify can reach it over HTTPS (a small VM/container, or locally behind a tunnel):
   PowerShell: `$env:REVENUELENS_WEBHOOK_SECRET = "<the webhook signing secret>"`, then
   `python scripts/run_webhook.py --host 0.0.0.0`.
3. In the store admin (Settings → Notifications → Webhooks) create an **Order creation** webhook, JSON format,
   pointing at `https://<your-host>/webhook`. Shopify signs requests with `X-Shopify-Hmac-Sha256`, which the
   receiver verifies; customer IDs are pseudonymised before storage.
4. View the events in the app at `?stream=webhook` (same machine / shared `REVENUELENS_LIVE_DIR`).
5. Keep the secret in environment variables only. Do not apply the inactivity model to this data without
   validating it on that store first.
