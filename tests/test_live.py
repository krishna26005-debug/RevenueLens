"""Live demo ingestion tests: idempotency, failures, restarts, webhook signatures.
All events here are SYNTHETIC test events."""
import json
import threading
import urllib.request
from datetime import datetime, timedelta

import pandas as pd
import pytest

from revenuelens.live.events import EventValidationError, OrderEvent, pseudonymise
from revenuelens.live.replay import ReplayController, ReplaySource, SourceUnavailable
from revenuelens.live.store import LiveStore
from revenuelens.live.webhook import make_handler, parse_request, sign_hex, sign_shopify

START = datetime(2011, 11, 1, 8, 0)


@pytest.fixture()
def feed(tmp_path):
    """SYNTHETIC replay feed: 30 events, one every 10 historical minutes."""
    rows = [{"seq": i + 1, "event_id": f"replay-{i:04d}", "source": "historical_replay",
             "event_type": "return" if i % 10 == 9 else "order",
             "event_ts": (START + timedelta(minutes=10 * i)).isoformat(), "customer_ref": f"C-{i % 7}",
             "country": "United Kingdom", "amount": -5.0 if i % 10 == 9 else 100.0 + i, "n_items": 3}
            for i in range(30)]
    p = tmp_path / "feed.parquet"
    pd.DataFrame(rows).to_parquet(p, index=False)
    return ReplaySource(p)


def event(i=1, **kw):
    d = dict(event_id=f"e-{i}", source="webhook_sandbox", event_type="order", event_ts="2024-01-01T10:00:00",
             customer_ref="C-x", country="UK", amount=10.0, n_items=1)
    d.update(kw)
    return OrderEvent(**d).validate()


def test_event_validation():
    with pytest.raises(EventValidationError):
        event(event_type="refund")
    with pytest.raises(EventValidationError):
        event(amount=-1)                       # orders cannot be negative
    with pytest.raises(EventValidationError):
        event(event_ts="yesterday")
    with pytest.raises(EventValidationError):
        OrderEvent.from_dict({"event_id": "x"})
    assert pseudonymise("123", "s") == pseudonymise("123", "s") != pseudonymise("123", "t")


def test_store_is_idempotent(tmp_path):
    s = LiveStore(tmp_path / "s.sqlite3")
    assert s.ingest([event(1), event(2)], "webhook_sandbox") == (2, 0)
    assert s.ingest([event(2), event(3)], "webhook_sandbox") == (1, 1)
    sm = s.summary()
    assert sm["events"] == 3 and sm["duplicates_rejected"] == 1 and sm["gross"] == pytest.approx(30.0)


def test_replay_advances_with_clock_and_reaches_storage(tmp_path, feed):
    store = LiveStore(tmp_path / "s.sqlite3")
    ctl = ReplayController(store, feed)
    assert ctl.tick(now=0).inserted == 0                    # paused: nothing delivered
    ctl.store.set_state(speed=60, last_tick_wall=1000)       # 1 historical minute per second
    ctl.start(speed=60)
    store.set_state(last_tick_wall=1000)
    r = ctl.tick(now=1000 + 25)                              # 25 historical minutes -> events at 0,10,20 min
    assert r.inserted == 3 and store.summary()["events"] == 3
    r = ctl.tick(now=1000 + 25 + 10)
    assert store.summary()["events"] == 4


def test_connection_failure_does_not_lose_events(tmp_path, feed):
    store = LiveStore(tmp_path / "s.sqlite3")
    ctl = ReplayController(store, feed)
    ctl.start(speed=600)
    store.set_state(last_tick_wall=0)
    ctl.set_outage(True)
    r = ctl.tick(now=20)
    assert r.status == "degraded" and r.error and store.summary()["events"] == 0
    assert store.get_state()["connection"] == "degraded"
    ctl.set_outage(False)
    r = ctl.tick(now=21)                                     # retry from the unchanged checkpoint
    assert r.status == "running" and store.summary()["events"] > 0
    assert store.summary()["failed_pulls"] == 1


def test_source_outage_flag_raises(feed):
    feed.outage = True
    with pytest.raises(SourceUnavailable):
        feed.fetch(0, START + timedelta(days=1))


def test_restart_resumes_from_checkpoint(tmp_path, feed):
    path = tmp_path / "s.sqlite3"
    ctl = ReplayController(LiveStore(path), feed)
    ctl.start(speed=60)
    ctl.store.set_state(last_tick_wall=0)
    ctl.tick(now=25)
    n_before = ctl.store.summary()["events"]
    # simulate a process restart: new objects, same file
    ctl2 = ReplayController(LiveStore(path), feed)
    assert ctl2.store.summary()["events"] == n_before
    assert ctl2.store.get_state()["replay_status"] == "running"
    ctl2.tick(now=26)
    seqs = ctl2.store.events().seq.tolist()
    assert len(seqs) == len(set(seqs))                       # nothing re-inserted


def test_resend_is_rejected_as_duplicates(tmp_path, feed):
    ctl = ReplayController(LiveStore(tmp_path / "s.sqlite3"), feed)
    ctl.start(speed=6000)
    ctl.store.set_state(last_tick_wall=0)
    ctl.tick(now=30)
    n = ctl.store.summary()["events"]
    ins, dup = ctl.resend_recent(5)
    assert ins == 0 and dup == 5 and ctl.store.summary()["events"] == n


def test_replay_completes(tmp_path, feed):
    ctl = ReplayController(LiveStore(tmp_path / "s.sqlite3"), feed)
    ctl.start(speed=10_000)
    ctl.store.set_state(last_tick_wall=0)
    status = None
    for t in range(1, 10):
        status = ctl.tick(now=t * 30).status
    assert status == "completed" and ctl.store.summary()["events"] == 30


def test_webhook_signature_and_payloads():
    secret = "test-secret"
    body = json.dumps({"events": [event(1).to_dict()]}).encode()
    evs = parse_request(body, {"X-RevenueLens-Signature": sign_hex(secret, body)}, secret, "salt")
    assert evs[0].event_id == "e-1"
    with pytest.raises(PermissionError):
        parse_request(body, {"X-RevenueLens-Signature": "bad"}, secret, "salt")
    with pytest.raises(PermissionError):
        parse_request(body, {}, secret, "salt")
    # SYNTHETIC Shopify-style payload
    shop = json.dumps({"id": 42, "created_at": "2024-03-01T10:00:00", "total_price": "99.50",
                       "customer": {"id": 7}, "shipping_address": {"country": "Canada"},
                       "line_items": [{"quantity": 2}, {"quantity": 1}]}).encode()
    e = parse_request(shop, {"X-Shopify-Hmac-Sha256": sign_shopify(secret, shop)}, secret, "salt")[0]
    assert e.event_id == "shopify-42" and e.amount == 99.5 and e.n_items == 3
    assert e.customer_ref.startswith("C-") and "7" != e.customer_ref     # pseudonymised


def test_webhook_http_end_to_end(tmp_path):
    from http.server import ThreadingHTTPServer
    store = LiveStore(tmp_path / "w.sqlite3")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store, "s3cret", "salt"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/webhook"
    try:
        body = json.dumps(event(9).to_dict()).encode()

        def post(sig):
            req = urllib.request.Request(url, data=body, method="POST",
                                         headers={"X-RevenueLens-Signature": sig, "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, None

        assert post(sign_hex("s3cret", body)) == (200, {"received": 1, "inserted": 1, "duplicates": 0})
        assert post(sign_hex("s3cret", body))[1]["duplicates"] == 1
        assert post("forged")[0] == 401
        assert store.summary()["events"] == 1
        assert (store.ingestion_log().status == "rejected").sum() == 1
    finally:
        srv.shutdown()
