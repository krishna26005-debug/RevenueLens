"""Send replay events to the webhook receiver over HTTP (local live-demo producer).

Usage (PowerShell, with the receiver running and the same secret set):
    python scripts/replay_producer.py --events 200 --batch 10 --interval 1 --duplicate-every 5

Demonstrates: event -> signed HTTP POST -> SQLite store -> dashboard.
Retries with exponential backoff when the receiver is unreachable; can resend
batches on purpose (--duplicate-every) to show duplicate handling.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time

import _bootstrap  # noqa: F401
import requests

from revenuelens.config import REPLAY_DIR
from revenuelens.live.replay import ReplaySource
from revenuelens.live.webhook import sign_hex

log = logging.getLogger("replay_producer")


def post_with_retry(url: str, body: bytes, secret: str, attempts: int = 5) -> dict | None:
    headers = {"Content-Type": "application/json", "X-RevenueLens-Signature": sign_hex(secret, body)}
    for i in range(attempts):
        try:
            r = requests.post(url, data=body, headers=headers, timeout=5)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as exc:
            wait = min(2 ** i, 15)
            log.warning("Delivery failed (%s); retry %d/%d in %ss", exc.__class__.__name__, i + 1, attempts, wait)
            time.sleep(wait)
    log.error("Giving up on this batch after %d attempts", attempts)
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8765/webhook")
    ap.add_argument("--events", type=int, default=200)
    ap.add_argument("--batch", type=int, default=10)
    ap.add_argument("--interval", type=float, default=1.0, help="seconds between batches")
    ap.add_argument("--duplicate-every", type=int, default=0, help="resend every Nth batch (0 = never)")
    args = ap.parse_args(argv)
    secret = os.environ.get("REVENUELENS_WEBHOOK_SECRET")
    if not secret:
        log.error("Set REVENUELENS_WEBHOOK_SECRET (same value as the receiver).")
        return 1
    src = ReplaySource(REPLAY_DIR / "replay_events.parquet")
    rows = src.df.head(args.events).to_dict(orient="records")
    for b, i in enumerate(range(0, len(rows), args.batch), start=1):
        body = json.dumps({"events": rows[i:i + args.batch]}, default=int).encode()
        res = post_with_retry(args.url, body, secret)
        log.info("Batch %d: %s", b, res)
        if args.duplicate_every and b % args.duplicate_every == 0:
            log.info("Resending batch %d on purpose: %s", b, post_with_retry(args.url, body, secret))
        time.sleep(args.interval)
    return 0


if __name__ == "__main__":
    sys.exit(main())
