"""Phase 6: historical campaign backtest on the held-out test snapshot.

Usage:
    python scripts/run_backtest.py

Writes artifacts/campaign_backtest.json (observed outcomes only).
"""
from __future__ import annotations

import logging
import sys

import _bootstrap  # noqa: F401
import pandas as pd

from revenuelens.config import ARTIFACTS_DIR
from revenuelens.simulation.campaign import STRATEGIES, backtest
from revenuelens.utils.io import read_json, write_json

log = logging.getLogger("run_backtest")


def main() -> int:
    path = ARTIFACTS_DIR / "predictions_test.parquet"
    if not path.exists():
        log.error("Missing %s. Run: python scripts/train_model.py", path)
        return 1
    test = pd.read_parquet(path)
    meta = read_json(ARTIFACTS_DIR / "model_metadata.json")
    out = {"test_cutoff": meta["split"]["test"], "population": int(len(test)),
           "observed_inactive": int(test["inactive_90d"].sum()), "strategies": STRATEGIES, "results": {}}
    for label, n in {"500": 500, "top_20pct": round(0.2 * len(test)), "1000": 1000}.items():
        bt = backtest(test, n)
        out["results"][label] = bt.to_dict(orient="records")
        log.info("Capacity %s (n=%d)\n%s", label, n, bt[["strategy", "selected", "observed_inactive", "precision",
                                                          "recall", "share_of_value_at_risk_captured"]].to_string())
    write_json(out, ARTIFACTS_DIR / "campaign_backtest.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
