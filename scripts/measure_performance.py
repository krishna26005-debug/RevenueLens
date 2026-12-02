"""Measure artifact sizes, data-load/query latency, page render time and memory.

Usage:
    python scripts/measure_performance.py
Writes reports/performance.json. Numbers depend on the machine; the report records it.
"""
from __future__ import annotations

import os
import platform
import statistics
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

import _bootstrap  # noqa: F401
import psutil

from revenuelens.analytics import queries as q
from revenuelens.config import APP_DATA_DIR, ARTIFACTS_DIR, REPLAY_DIR, REPORTS_DIR, REPO_ROOT
from revenuelens.utils.io import write_json

PAGES = ["overview", "retention", "segments", "revenue", "prediction", "campaign", "live", "methodology"]


def dir_size(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def timed(fn, n=5):
    ts = []
    for _ in range(n):
        t = time.perf_counter()
        fn()
        ts.append(time.perf_counter() - t)
    return round(statistics.median(ts) * 1000, 1)


def main() -> int:
    proc = psutil.Process()
    rss0 = proc.memory_info().rss
    out = {"machine": {"os": platform.platform(), "python": platform.python_version(),
                       "cpu_count": os.cpu_count()},
           "sizes_bytes": {"app_tables": dir_size(APP_DATA_DIR), "artifacts": dir_size(ARTIFACTS_DIR),
                           "replay_feed": dir_size(REPLAY_DIR)}}
    t = time.perf_counter()
    con = q.connect()
    out["load_app_tables_ms"] = round((time.perf_counter() - t) * 1000, 1)
    out["rss_after_load_mb"] = round(proc.memory_info().rss / 2**20, 1)
    out["rss_delta_load_mb"] = round((proc.memory_info().rss - rss0) / 2**20, 1)

    full = q.Filters(date(2009, 12, 1), date(2011, 12, 1))
    narrow = q.Filters(date(2011, 1, 1), date(2011, 6, 1), ("Germany", "France"))
    out["query_median_ms"] = {}
    for name in ["kpis", "monthly_trend", "cohort_table", "rfm_segments", "revenue_by_country", "top_products",
                 "product_concentration", "one_time_vs_repeat", "insights"]:
        fn = getattr(q, name)
        out["query_median_ms"][name] = {"all_data": timed(lambda: fn(con, full)),
                                        "filtered": timed(lambda: fn(con, narrow))}

    from streamlit.testing.v1 import AppTest
    os.environ["REVENUELENS_LIVE_DIR"] = tempfile.mkdtemp()
    app = str(REPO_ROOT / "app" / "app.py")
    out["page_render_s"] = {}
    for page in PAGES:
        at = AppTest.from_file(app, default_timeout=180)
        if page != "overview":
            at.switch_page(f"views/{page}.py")
        t = time.perf_counter()
        at.run()
        first = time.perf_counter() - t
        t = time.perf_counter()
        at.run()                                   # rerun: caches warm
        second = time.perf_counter() - t
        out["page_render_s"][page] = {"first_run": round(first, 2), "rerun": round(second, 2),
                                      "exception": bool(at.exception)}
    out["rss_after_all_pages_mb"] = round(proc.memory_info().rss / 2**20, 1)
    write_json(out, REPORTS_DIR / "performance.json")
    import json
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
