"""SQLite event store for the live demo.

Why SQLite: it ships with Python, needs no server, survives process restarts
(file-backed), and with WAL mode supports a writer (ingestion) and readers
(dashboard) at the same time. It is kept completely separate from the
historical analytics data.

Idempotency: `event_id` is the primary key and inserts use INSERT OR IGNORE,
so redelivered or replayed events are counted as duplicates, never twice.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import pandas as pd

from revenuelens.live.events import OrderEvent

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    event_id     TEXT PRIMARY KEY,
    source       TEXT NOT NULL,
    event_type   TEXT NOT NULL,
    event_ts     TEXT NOT NULL,
    received_at  TEXT NOT NULL,
    customer_ref TEXT NOT NULL,
    country      TEXT NOT NULL,
    amount       REAL NOT NULL,
    n_items      INTEGER NOT NULL,
    seq          INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_events_ts ON events(event_ts);
CREATE TABLE IF NOT EXISTS ingestion_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    at          TEXT NOT NULL,
    source      TEXT NOT NULL,
    status      TEXT NOT NULL,          -- success | failed | rejected
    received    INTEGER NOT NULL,
    inserted    INTEGER NOT NULL,
    duplicates  INTEGER NOT NULL,
    message     TEXT
);
CREATE TABLE IF NOT EXISTS state (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class LiveStore:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as con:
            con.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        con = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA busy_timeout=10000")
            yield con
        finally:
            con.close()

    # -- writes -----------------------------------------------------------------
    def ingest(self, events: Iterable[OrderEvent], source: str) -> tuple[int, int]:
        """Insert events atomically. Returns (inserted, duplicates)."""
        events = list(events)
        received_at = utc_now()
        with self._conn() as con:
            con.execute("BEGIN IMMEDIATE")
            try:
                before = con.execute("SELECT count(*) FROM events").fetchone()[0]
                con.executemany(
                    "INSERT OR IGNORE INTO events VALUES (?,?,?,?,?,?,?,?,?,?)",
                    [(e.event_id, e.source, e.event_type, e.event_ts, received_at, e.customer_ref,
                      e.country, e.amount, e.n_items, e.seq) for e in events],
                )
                inserted = con.execute("SELECT count(*) FROM events").fetchone()[0] - before
                dups = len(events) - inserted
                con.execute(
                    "INSERT INTO ingestion_log(at, source, status, received, inserted, duplicates, message) "
                    "VALUES (?,?,?,?,?,?,?)", (received_at, source, "success", len(events), inserted, dups, None))
                con.execute("INSERT OR REPLACE INTO state VALUES ('last_success_at', ?)", (received_at,))
                con.execute("COMMIT")
            except Exception:
                con.execute("ROLLBACK")
                raise
        return inserted, dups

    def log_failure(self, source: str, message: str, status: str = "failed", received: int = 0) -> None:
        with self._conn() as con:
            con.execute(
                "INSERT INTO ingestion_log(at, source, status, received, inserted, duplicates, message) "
                "VALUES (?,?,?,?,0,0,?)", (utc_now(), source, status, received, message[:500]))
            con.execute("INSERT OR REPLACE INTO state VALUES ('last_failure_at', ?)", (utc_now(),))

    def set_state(self, **kv) -> None:
        with self._conn() as con:
            con.executemany("INSERT OR REPLACE INTO state VALUES (?, ?)",
                            [(k, None if v is None else str(v)) for k, v in kv.items()])

    def reset(self) -> None:
        with self._conn() as con:
            con.executescript("DELETE FROM events; DELETE FROM ingestion_log; DELETE FROM state;")

    # -- reads ------------------------------------------------------------------
    def get_state(self) -> dict[str, str]:
        with self._conn() as con:
            return dict(con.execute("SELECT key, value FROM state").fetchall())

    def max_seq(self, source: str = "historical_replay") -> int:
        with self._conn() as con:
            return int(con.execute("SELECT coalesce(max(seq), 0) FROM events WHERE source = ?",
                                   (source,)).fetchone()[0])

    def events(self, limit: int | None = None) -> pd.DataFrame:
        q = "SELECT * FROM events ORDER BY event_ts DESC, event_id DESC"
        if limit:
            q += f" LIMIT {int(limit)}"
        with self._conn() as con:
            return pd.read_sql_query(q, con)

    def ingestion_log(self, limit: int = 20) -> pd.DataFrame:
        with self._conn() as con:
            return pd.read_sql_query(f"SELECT * FROM ingestion_log ORDER BY id DESC LIMIT {int(limit)}", con)

    def summary(self) -> dict:
        with self._conn() as con:
            row = con.execute("""
                SELECT count(*),
                       coalesce(sum(event_type = 'order'), 0),
                       coalesce(sum(event_type = 'return'), 0),
                       coalesce(sum(CASE WHEN event_type = 'order' THEN amount END), 0),
                       coalesce(sum(amount), 0),
                       count(DISTINCT customer_ref),
                       max(event_ts), max(received_at)
                FROM events""").fetchone()
            dups = con.execute("SELECT coalesce(sum(duplicates), 0) FROM ingestion_log").fetchone()[0]
            fails = con.execute("SELECT count(*) FROM ingestion_log WHERE status <> 'success'").fetchone()[0]
        return {"events": row[0], "orders": row[1], "returns": row[2], "gross": row[3], "net": row[4],
                "customers": row[5], "latest_event_ts": row[6], "latest_received_at": row[7],
                "duplicates_rejected": dups, "failed_pulls": fails}
