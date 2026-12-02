"""Build the live-demo replay feed from real historical orders and returns.

Usage:
    python scripts/build_replay_feed.py [--start 2011-11-01]

Takes orders and credit notes from --start to the end of the data, replaces
customer IDs with salted one-way pseudonyms (the salt is random and discarded),
and writes data/replay/replay_events.parquet. The historical timestamp of every
event is preserved.
"""
from __future__ import annotations

import argparse
import logging
import secrets
import sys

import _bootstrap  # noqa: F401
import duckdb
import pandas as pd

from revenuelens.config import REPLAY_DIR, WAREHOUSE_PATH, ensure_dirs
from revenuelens.live.events import OrderEvent, pseudonymise
from revenuelens.utils.io import atomic_write_parquet

log = logging.getLogger("build_replay_feed")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2011-11-01")
    args = ap.parse_args(argv)
    if not WAREHOUSE_PATH.exists():
        log.error("Missing warehouse. Run scripts/build_warehouse.py first.")
        return 1
    ensure_dirs()
    with duckdb.connect(str(WAREHOUSE_PATH), read_only=True) as con:
        df = con.execute(f"""
            SELECT 'order' AS event_type, invoice_no, customer_id, country, order_ts AS ts,
                   gross_value AS amount, units AS n_items
            FROM fct_orders WHERE order_ts >= DATE '{args.start}'
            UNION ALL
            SELECT 'return', invoice_no, customer_id, country, return_ts,
                   -return_value, units_returned
            FROM fct_returns WHERE return_ts >= DATE '{args.start}'
            ORDER BY ts, invoice_no
        """).df()
    salt = secrets.token_hex(16)  # discarded: pseudonyms cannot be mapped back
    df["customer_ref"] = [pseudonymise(c, salt) if isinstance(c, str) else "anonymous" for c in df["customer_id"]]
    out = pd.DataFrame({
        "seq": range(1, len(df) + 1),
        # Hashed with the discarded salt so events cannot be joined back to invoices/customers.
        "event_id": ["replay-" + pseudonymise(str(i), salt)[2:] for i in df["invoice_no"]],
        "source": "historical_replay",
        "event_type": df["event_type"],
        "event_ts": pd.to_datetime(df["ts"]).dt.strftime("%Y-%m-%dT%H:%M:%S"),
        "customer_ref": df["customer_ref"],
        "country": df["country"].astype(str),
        "amount": df["amount"].astype(float).round(2),
        "n_items": df["n_items"].astype(int),
    })
    for r in out.head(50).to_dict(orient="records"):
        OrderEvent.from_dict(r)  # schema sanity check
    atomic_write_parquet(out, REPLAY_DIR / "replay_events.parquet")
    log.info("Replay feed: %d events (%d orders, %d returns) from %s to %s", len(out),
             (out.event_type == "order").sum(), (out.event_type == "return").sum(),
             out.event_ts.iloc[0], out.event_ts.iloc[-1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
