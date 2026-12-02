"""Start the signed webhook receiver for the live demo (local use).

Usage (PowerShell):
    $env:REVENUELENS_WEBHOOK_SECRET = "<a long random string>"
    python scripts/run_webhook.py --port 8765

Events are stored in the live-demo stream named "webhook"
(view it in the app: Live Demo page -> stream "webhook").
"""
from __future__ import annotations

import argparse
import logging
import sys

import _bootstrap  # noqa: F401

from revenuelens.live.paths import stream_path
from revenuelens.live.store import LiveStore
from revenuelens.live.webhook import serve

log = logging.getLogger("run_webhook")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--stream", default="webhook")
    args = ap.parse_args(argv)
    store = LiveStore(stream_path(args.stream))
    try:
        server = serve(store, args.host, args.port)
    except RuntimeError as exc:
        log.error("%s", exc)
        return 1
    log.info("Webhook receiver on http://%s:%d/webhook -> %s", args.host, args.port, store.path)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
