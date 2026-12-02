"""Build the DuckDB analytical layer from the SQL files in `sql/models/`.

The SQL files are the source of truth for metric logic. They are templated only
with trusted constants (file paths, dates, integers) defined in this module.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pandas as pd

from revenuelens.config import ELIGIBILITY_LOOKBACK_DAYS, HORIZON_DAYS, SQL_DIR

log = logging.getLogger(__name__)

MODEL_DIR = SQL_DIR / "models"
CHECKS_FILE = SQL_DIR / "checks" / "reconciliation_checks.sql"


@dataclass
class CheckResult:
    name: str
    passed: bool
    failing_rows: int
    detail: str = ""


def monthly_cutoffs(first: date, last: date) -> list[date]:
    out, d = [], date(first.year, first.month, 1)
    while d <= last:
        out.append(d)
        d = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return out


def default_cutoffs(data_end: date, horizon: int = HORIZON_DAYS) -> list[date]:
    """Monthly cutoffs with a complete label window, plus a scoring cutoff.

    The first cutoff (2010-03-01) leaves three months of history. The last labelled
    cutoff is the latest month start whose horizon fits inside the data. The
    scoring cutoff is the day after the data ends (no label available).
    """
    last_labelled = data_end + timedelta(days=1) - timedelta(days=horizon)
    cutoffs = monthly_cutoffs(date(2010, 3, 1), last_labelled)
    scoring = data_end + timedelta(days=1)
    return cutoffs + [scoring]


def render_sql(text: str, params: dict[str, object]) -> str:
    def sub(match: re.Match) -> str:
        key = match.group(1)
        if key not in params:
            raise KeyError(f"SQL template parameter '{key}' not provided")
        return str(params[key])
    return re.sub(r"\{([a-z_]+)\}", sub, text)


def build_warehouse(con: duckdb.DuckDBPyConnection, clean_path: Path,
                    cutoffs: list[date] | None = None, model_dir: Path = MODEL_DIR) -> dict:
    """Execute every model file in order. Returns the parameters used."""
    con.execute(f"CREATE OR REPLACE TABLE stg_transactions AS SELECT * FROM read_parquet('{Path(clean_path).as_posix()}')")
    data_end: date = con.execute("SELECT CAST(max(invoice_ts) AS DATE) FROM stg_transactions").fetchone()[0]
    if cutoffs is None:
        cutoffs = default_cutoffs(data_end)
    params = {
        "clean_path": Path(clean_path).as_posix(),
        "analysis_date": (data_end + timedelta(days=1)).isoformat(),
        "horizon": HORIZON_DAYS,
        "lookback": ELIGIBILITY_LOOKBACK_DAYS,
        "cutoff_list": ", ".join(f"DATE '{c.isoformat()}'" for c in cutoffs),
    }
    for f in sorted(model_dir.glob("*.sql")):
        log.info("Building %s", f.stem)
        con.execute(render_sql(f.read_text(encoding="utf-8"), params))
    return {"data_end": data_end, "analysis_date": params["analysis_date"], "cutoffs": cutoffs}


def run_checks(con: duckdb.DuckDBPyConnection, checks_file: Path = CHECKS_FILE) -> list[CheckResult]:
    text = checks_file.read_text(encoding="utf-8")
    parts = re.split(r"^-- @check (\S+)\s*$", text, flags=re.MULTILINE)
    results = []
    for name, sql in zip(parts[1::2], parts[2::2]):
        df: pd.DataFrame = con.execute(sql).df()
        results.append(CheckResult(name, df.empty, len(df), "" if df.empty else df.head(3).to_string()))
    return results
