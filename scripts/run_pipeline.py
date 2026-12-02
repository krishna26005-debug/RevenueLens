"""Run the full reproducible pipeline, in order:

    1. prepare_data.py      download/validate/clean/profile the raw dataset
    2. build_warehouse.py   DuckDB SQL models + reconciliation checks + app tables
    3. train_model.py       chronological train/validate/test + artifacts
    4. run_backtest.py      observed campaign backtest
    5. build_replay_feed.py live-demo replay feed
    6. generate_results_report.py  reports/PROJECT_RESULTS.md from the outputs

Usage:
    python scripts/run_pipeline.py

Each step is idempotent; the pipeline stops at the first failure.
"""
from __future__ import annotations

import logging
import sys
import time

import _bootstrap  # noqa: F401
import build_replay_feed
import build_warehouse
import generate_results_report
import run_business_questions
import prepare_data
import run_backtest
import train_model

log = logging.getLogger("run_pipeline")

STEPS = [
    ("prepare_data", lambda: prepare_data.main([])),
    ("build_warehouse", build_warehouse.main),
    ("train_model", train_model.main),
    ("run_backtest", run_backtest.main),
    ("build_replay_feed", lambda: build_replay_feed.main([])),
    ("run_business_questions", run_business_questions.main),
    ("generate_results_report", generate_results_report.main),
]


def main() -> int:
    t0 = time.perf_counter()
    for name, fn in STEPS:
        log.info("=== %s ===", name)
        t = time.perf_counter()
        code = fn()
        log.info("=== %s finished with code %s in %.1fs ===", name, code, time.perf_counter() - t)
        if code:
            log.error("Pipeline stopped at %s", name)
            return code
    log.info("Pipeline complete in %.1fs", time.perf_counter() - t0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
