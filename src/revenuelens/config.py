"""Central configuration: paths, dataset metadata, and analysis constants.

All paths are derived from the repository root so nothing is machine specific.
Selected locations can be overridden with environment variables (see README).
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _env_path(var: str, default: Path) -> Path:
    value = os.environ.get(var)
    return Path(value).expanduser().resolve() if value else default


DATA_DIR = _env_path("REVENUELENS_DATA_DIR", REPO_ROOT / "data")
RAW_DIR = DATA_DIR / "raw"
INTERIM_DIR = DATA_DIR / "interim"
PROCESSED_DIR = DATA_DIR / "processed"
APP_DATA_DIR = PROCESSED_DIR / "app"          # small, committed, read by the app
REPLAY_DIR = DATA_DIR / "replay"              # committed replay feed for live demo
ARTIFACTS_DIR = REPO_ROOT / "artifacts"       # model + metadata, committed
REPORTS_DIR = REPO_ROOT / "reports"
SQL_DIR = REPO_ROOT / "sql"

# Public source repository, linked from the Methodology page.
REPO_URL: str = os.environ.get("REVENUELENS_REPO_URL") or "https://github.com/krishna26005-debug/RevenueLens"

WAREHOUSE_PATH =PROCESSED_DIR / "warehouse.duckdb"   # rebuilt by pipeline, not committed
CLEAN_TRANSACTIONS_PATH = PROCESSED_DIR / "transactions_clean.parquet"


@dataclass(frozen=True)
class DatasetInfo:
    name: str = "Online Retail II"
    page_url: str = "https://archive.ics.uci.edu/dataset/502/online+retail+ii"
    download_url: str = "https://archive.ics.uci.edu/static/public/502/online+retail+ii.zip"
    zip_name: str = "online_retail_ii.zip"
    xlsx_name: str = "online_retail_II.xlsx"
    # Verified on 2026-12-02 against the file downloaded from the UCI archive.
    zip_sha256: str = "572e36277c2390fbfde10664750731e0a86f55e33470d91919085f0408e67bfb"
    xlsx_sha256: str = "bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980"
    license: str = "Creative Commons Attribution 4.0 International (CC BY 4.0)"
    doi: str = "10.24432/C5CG6D"
    citation: str = "Chen, D. (2012). Online Retail II [Dataset]. UCI Machine Learning Repository."


DATASET = DatasetInfo()

# Stock codes that are not merchandise (postage, fees, manual adjustments, vouchers, tests).
NON_MERCHANDISE_CODES = frozenset(
    {
        "POST", "DOT", "C2", "M", "D", "S", "B", "CRUK", "BANK CHARGES",
        "AMAZONFEE", "ADJUST", "ADJUST2", "TEST001", "TEST002",
    }
)
NON_MERCHANDISE_PREFIXES = ("gift_",)

# Modelling constants
HORIZON_DAYS = 90               # label window length
ELIGIBILITY_LOOKBACK_DAYS = 365  # customer must have ordered within this window before the cutoff
RANDOM_SEED = 42


def ensure_dirs() -> None:
    for d in (RAW_DIR, INTERIM_DIR, PROCESSED_DIR, APP_DATA_DIR, REPLAY_DIR, ARTIFACTS_DIR, REPORTS_DIR):
        d.mkdir(parents=True, exist_ok=True)
