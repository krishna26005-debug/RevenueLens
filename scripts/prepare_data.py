"""Phase 2: download/locate, validate, clean and profile the raw dataset.

Usage:
    python scripts/prepare_data.py [--no-download] [--allow-checksum-mismatch]

Outputs (overwritten atomically, safe to rerun):
    data/processed/transactions_clean.parquet
    reports/data_quality.json
    reports/DATA_QUALITY_REPORT.md
"""
from __future__ import annotations

import argparse
import logging
import sys
import time

import _bootstrap  # noqa: F401

from revenuelens.config import CLEAN_TRANSACTIONS_PATH, REPORTS_DIR, ensure_dirs
from revenuelens.data.acquire import DataAcquisitionError, load_workbook, locate_or_download_xlsx
from revenuelens.data.clean import OverlapMismatchError, SchemaError, clean_transactions
from revenuelens.data.quality import build_quality_profile, render_quality_markdown
from revenuelens.utils.io import atomic_write_parquet, atomic_write_text, write_json

log = logging.getLogger("prepare_data")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--no-download", action="store_true", help="fail instead of downloading the raw file")
    ap.add_argument("--allow-checksum-mismatch", action="store_true")
    args = ap.parse_args(argv)

    t0 = time.perf_counter()
    ensure_dirs()
    try:
        xlsx = locate_or_download_xlsx(download=not args.no_download,
                                       strict_checksum=not args.allow_checksum_mismatch)
        raw_frames, sha = load_workbook(xlsx)
        clean, combined = clean_transactions(list(raw_frames.values()))
    except (DataAcquisitionError, SchemaError, OverlapMismatchError) as exc:
        log.error("%s", exc)
        return 1

    atomic_write_parquet(clean, CLEAN_TRANSACTIONS_PATH)
    profile = build_quality_profile(raw_frames, clean, combined.overlap_rows_removed, combined.notes, sha)
    write_json(profile, REPORTS_DIR / "data_quality.json")
    atomic_write_text(render_quality_markdown(profile), REPORTS_DIR / "DATA_QUALITY_REPORT.md")

    log.info("Clean rows: %s | date range %s -> %s", f"{len(clean):,}", profile["date_min"], profile["date_max"])
    log.info("Net revenue: £%s", f"{profile['revenue']['net_revenue']:,.2f}")
    log.info("Done in %.1fs", time.perf_counter() - t0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
