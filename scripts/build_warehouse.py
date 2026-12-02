"""Phase 3: build the DuckDB warehouse, run reconciliation checks, export app tables.

Usage:
    python scripts/build_warehouse.py

Reads data/processed/transactions_clean.parquet (run prepare_data.py first).
Writes data/processed/warehouse.duckdb, data/processed/app/*.parquet,
reports/reconciliation_checks.json. Exits non-zero if any check fails.
"""
from __future__ import annotations

import logging
import sys
import time

import _bootstrap  # noqa: F401
import duckdb

from revenuelens.config import (APP_DATA_DIR, CLEAN_TRANSACTIONS_PATH, PROCESSED_DIR, REPORTS_DIR,
                                WAREHOUSE_PATH, ensure_dirs)
from revenuelens.utils.io import write_json
from revenuelens.warehouse import build_warehouse, run_checks

log = logging.getLogger("build_warehouse")

# Tables the Streamlit app reads (small enough to commit; derived data, CC BY 4.0).
APP_TABLES = {
    "fct_orders": "SELECT invoice_no, customer_id, country, order_ts, order_date, order_month, "
                  "n_lines, n_products, units, gross_value FROM fct_orders",
    "fct_returns": "SELECT invoice_no, customer_id, country, return_ts, return_date, return_month, "
                   "units_returned, return_value FROM fct_returns",
    "dim_customers": "SELECT * FROM dim_customers",
    "customer_rfm": "SELECT * FROM customer_rfm",
    "monthly_kpis": "SELECT * FROM monthly_kpis",
    "cohort_retention": "SELECT * FROM cohort_retention",
    "product_monthly": "SELECT * FROM product_monthly",
}


def main() -> int:
    if not CLEAN_TRANSACTIONS_PATH.exists():
        log.error("Missing %s. Run: python scripts/prepare_data.py", CLEAN_TRANSACTIONS_PATH)
        return 1
    ensure_dirs()
    t0 = time.perf_counter()
    tmp_path = PROCESSED_DIR / "warehouse.duckdb.tmp"
    tmp_path.unlink(missing_ok=True)
    con = duckdb.connect(str(tmp_path))
    meta = build_warehouse(con, CLEAN_TRANSACTIONS_PATH)
    results = run_checks(con)
    for r in results:
        log.info("%-45s %s", r.name, "PASS" if r.passed else f"FAIL\n{r.detail}")
    for table, query in APP_TABLES.items():
        out = (APP_DATA_DIR / f"{table}.parquet").as_posix()
        con.execute(f"COPY ({query}) TO '{out}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    counts = {t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
              for t in ["stg_transactions", "fct_sale_lines", "fct_orders", "fct_returns", "dim_customers",
                        "monthly_kpis", "cohort_retention", "customer_rfm", "product_monthly", "customer_snapshots"]}
    con.close()
    WAREHOUSE_PATH.unlink(missing_ok=True)
    tmp_path.replace(WAREHOUSE_PATH)

    write_json({"data_end": meta["data_end"].isoformat(), "analysis_date": meta["analysis_date"],
                "cutoffs": [c.isoformat() for c in meta["cutoffs"]], "table_rows": counts,
                "checks": [r.__dict__ for r in results]}, REPORTS_DIR / "reconciliation_checks.json")
    log.info("Tables: %s", counts)
    n_fail = sum(not r.passed for r in results)
    log.info("%d/%d checks passed in %.1fs", len(results) - n_fail, len(results), time.perf_counter() - t0)
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
