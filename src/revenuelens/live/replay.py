"""Historical event replay: feeds real (pseudonymised) 2011 orders into the live
store over time, as if they were arriving now.

Every replayed event keeps its ORIGINAL historical timestamp; the time it was
received by the store is recorded separately. Replayed events are never
presented as current purchases.

Delivery semantics: the source is read from a checkpoint (the highest sequence
number already stored). A failed pull leaves the checkpoint unchanged, so it is
retried on the next tick (at-least-once). The store ignores duplicate event_ids,
so the end result is effectively exactly-once, including across restarts.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

from revenuelens.live.events import OrderEvent
from revenuelens.live.store import LiveStore

SOURCE = "historical_replay"
MAX_CATCHUP_SECONDS = 30.0     # cap on wall-clock time credited per tick (e.g. after a restart)
DEFAULT_BATCH = 250


class SourceUnavailable(ConnectionError):
    """The upstream event source could not be reached."""


class ReplaySource:
    """Reads the committed replay feed (a Parquet file of historical events)."""

    def __init__(self, path: Path):
        if not Path(path).exists():
            raise FileNotFoundError(f"Replay feed not found: {path}. Run scripts/build_replay_feed.py")
        self.df = pd.read_parquet(path).sort_values("seq").reset_index(drop=True)
        self.start = datetime.fromisoformat(self.df["event_ts"].iloc[0])
        self.end = datetime.fromisoformat(self.df["event_ts"].iloc[-1])
        self.outage = False   # toggled to simulate a connection failure

    def __len__(self) -> int:
        return len(self.df)

    def fetch(self, after_seq: int, until_ts: datetime, limit: int = DEFAULT_BATCH) -> list[OrderEvent]:
        if self.outage:
            raise SourceUnavailable("Replay source unreachable (simulated outage)")
        rows = self.df[(self.df["seq"] > after_seq) & (self.df["event_ts"] <= until_ts.isoformat())].head(limit)
        return [OrderEvent.from_dict(r) for r in rows.to_dict(orient="records")]

    def events_by_seq(self, first: int, last: int) -> list[OrderEvent]:
        rows = self.df[(self.df["seq"] >= first) & (self.df["seq"] <= last)]
        return [OrderEvent.from_dict(r) for r in rows.to_dict(orient="records")]


@dataclass
class TickResult:
    status: str            # running | paused | completed | degraded
    fetched: int = 0
    inserted: int = 0
    duplicates: int = 0
    error: str | None = None
    replay_clock: str | None = None


class ReplayController:
    def __init__(self, store: LiveStore, source: ReplaySource):
        self.store, self.source = store, source
        st = store.get_state()
        if "replay_clock" not in st:
            store.set_state(replay_clock=(source.start - timedelta(seconds=1)).isoformat(),
                            replay_status="paused", speed=3600, last_tick_wall=time.time())

    # -- controls -----------------------------------------------------------------
    def start(self, speed: float | None = None) -> None:
        kv = {"replay_status": "running", "last_tick_wall": time.time()}
        if speed:
            kv["speed"] = float(speed)
        self.store.set_state(**kv)

    def pause(self) -> None:
        self.store.set_state(replay_status="paused")

    def set_outage(self, on: bool) -> None:
        self.store.set_state(simulate_outage="1" if on else "0")

    def set_speed(self, speed: float) -> None:
        self.store.set_state(speed=float(speed))

    def reset(self) -> None:
        self.store.reset()
        self.store.set_state(replay_clock=(self.source.start - timedelta(seconds=1)).isoformat(),
                             replay_status="paused", speed=3600, last_tick_wall=time.time())

    def resend_recent(self, n: int = 20) -> tuple[int, int]:
        """Redeliver the last n stored replay events (demonstrates duplicate handling)."""
        last = self.store.max_seq(SOURCE)
        if last == 0:
            return 0, 0
        return self.store.ingest(self.source.events_by_seq(max(1, last - n + 1), last), source=SOURCE)

    # -- the ingestion step ----------------------------------------------------------
    def tick(self, now: float | None = None, batch: int = DEFAULT_BATCH) -> TickResult:
        now = time.time() if now is None else now
        st = self.store.get_state()
        status = st.get("replay_status", "paused")
        clock = datetime.fromisoformat(st["replay_clock"])
        if status == "running":
            elapsed = max(0.0, min(now - float(st.get("last_tick_wall", now)), MAX_CATCHUP_SECONDS))
            clock = min(clock + timedelta(seconds=elapsed * float(st.get("speed", 3600))),
                        self.source.end + timedelta(seconds=1))
            self.store.set_state(replay_clock=clock.isoformat(), last_tick_wall=now)
        elif status == "completed":
            return TickResult("completed", replay_clock=clock.isoformat())

        checkpoint = self.store.max_seq(SOURCE)
        try:
            if st.get("simulate_outage") == "1":   # per-stream switch used by the demo UI
                raise SourceUnavailable("Replay source unreachable (simulated outage)")
            events = self.source.fetch(checkpoint, clock, limit=batch)
        except SourceUnavailable as exc:
            self.store.log_failure(SOURCE, str(exc))
            self.store.set_state(connection="degraded")
            return TickResult("degraded", error=str(exc), replay_clock=clock.isoformat())

        inserted = dups = 0
        if events:
            inserted, dups = self.store.ingest(events, source=SOURCE)
        self.store.set_state(connection="connected")
        if self.store.max_seq(SOURCE) >= int(self.source.df["seq"].max()):
            self.store.set_state(replay_status="completed")
            status = "completed"
        return TickResult(status, len(events), inserted, dups, replay_clock=clock.isoformat())
