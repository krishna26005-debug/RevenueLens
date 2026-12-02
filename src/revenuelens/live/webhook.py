"""Signed webhook receiver (standard library only).

POST /webhook   body: one event object or {"events": [...]}
                header X-RevenueLens-Signature: hex HMAC-SHA256(secret, raw body)
            or  Shopify "orders/create" payload with header
                X-Shopify-Hmac-Sha256: base64 HMAC-SHA256(secret, raw body)
GET  /health    liveness + store summary

The secret is read from the REVENUELENS_WEBHOOK_SECRET environment variable and
is never logged or stored. Requests with a missing/invalid signature are
rejected (401) and logged as 'rejected'.

The Shopify mapping is tested only with synthetic payloads; it has not been
exercised against a real Shopify sandbox store in this project.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from revenuelens.live.events import EventValidationError, OrderEvent, pseudonymise
from revenuelens.live.store import LiveStore

log = logging.getLogger(__name__)
SOURCE = "webhook_sandbox"
MAX_BODY = 1_000_000


def sign_hex(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def sign_shopify(secret: str, body: bytes) -> str:
    return base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()


def shopify_order_to_event(payload: dict, salt: str) -> OrderEvent:
    """Map a Shopify orders/create webhook payload to an OrderEvent."""
    customer = payload.get("customer") or {}
    cust_id = customer.get("id")
    address = payload.get("shipping_address") or payload.get("billing_address") or {}
    return OrderEvent(
        event_id=f"shopify-{payload['id']}",
        source=SOURCE,
        event_type="order",
        event_ts=str(payload["created_at"]),
        customer_ref=pseudonymise(str(cust_id), salt) if cust_id else "anonymous",
        country=str(address.get("country") or "Unknown"),
        amount=float(payload.get("total_price") or 0),
        n_items=sum(int(li.get("quantity", 0)) for li in payload.get("line_items", [])),
    ).validate()


def parse_request(body: bytes, headers: dict[str, str], secret: str, salt: str) -> list[OrderEvent]:
    """Verify the signature and return validated events. Raises PermissionError / EventValidationError."""
    h = {k.lower(): v for k, v in headers.items()}
    if "x-shopify-hmac-sha256" in h:
        if not hmac.compare_digest(sign_shopify(secret, body), h["x-shopify-hmac-sha256"]):
            raise PermissionError("invalid Shopify signature")
        return [shopify_order_to_event(json.loads(body), salt)]
    sig = h.get("x-revenuelens-signature", "")
    if not sig or not hmac.compare_digest(sign_hex(secret, body), sig):
        raise PermissionError("missing or invalid signature")
    data = json.loads(body)
    items = data.get("events", [data]) if isinstance(data, dict) else data
    events = [OrderEvent.from_dict(d) for d in items]
    for e in events:
        if e.source != SOURCE and e.source != "historical_replay":
            raise EventValidationError("unexpected source")
    return events


def make_handler(store: LiveStore, secret: str, salt: str):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, obj: dict) -> None:
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802
            if self.path == "/health":
                self._send(200, {"status": "ok", "store": store.summary()})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):  # noqa: N802
            if self.path != "/webhook":
                return self._send(404, {"error": "not found"})
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0 or length > MAX_BODY:
                return self._send(413, {"error": "empty or too large"})
            body = self.rfile.read(length)
            try:
                events = parse_request(body, dict(self.headers), secret, salt)
            except PermissionError as exc:
                store.log_failure(SOURCE, str(exc), status="rejected")
                return self._send(401, {"error": str(exc)})
            except (EventValidationError, json.JSONDecodeError, KeyError) as exc:
                store.log_failure(SOURCE, f"invalid payload: {exc}", status="rejected")
                return self._send(400, {"error": f"invalid payload: {exc}"})
            inserted, dups = store.ingest(events, source=SOURCE)
            self._send(200, {"received": len(events), "inserted": inserted, "duplicates": dups})

        def log_message(self, fmt, *args):  # route to logging, never print bodies
            log.info("%s %s", self.address_string(), fmt % args)

    return Handler


def serve(store: LiveStore, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    secret = os.environ.get("REVENUELENS_WEBHOOK_SECRET")
    if not secret:
        raise RuntimeError("Set REVENUELENS_WEBHOOK_SECRET before starting the webhook receiver.")
    salt = os.environ.get("REVENUELENS_PSEUDONYM_SALT", secret)
    return ThreadingHTTPServer((host, port), make_handler(store, secret, salt))
