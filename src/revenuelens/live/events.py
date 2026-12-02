"""Event schema shared by the replay feed and the webhook receiver."""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from datetime import datetime

VALID_SOURCES = {"historical_replay", "webhook_sandbox"}
VALID_TYPES = {"order", "return"}


class EventValidationError(ValueError):
    pass


@dataclass(frozen=True)
class OrderEvent:
    event_id: str            # globally unique, deterministic -> duplicates are detectable
    source: str              # historical_replay | webhook_sandbox
    event_type: str          # order | return
    event_ts: str            # ISO timestamp when the event originally happened
    customer_ref: str        # pseudonymous reference, never a raw identifier
    country: str
    amount: float            # GBP; negative for returns
    n_items: int
    seq: int = 0             # position in the replay feed (0 for webhook events)

    def validate(self) -> "OrderEvent":
        if not self.event_id or len(self.event_id) > 128:
            raise EventValidationError("event_id is required (max 128 chars)")
        if self.source not in VALID_SOURCES:
            raise EventValidationError(f"source must be one of {sorted(VALID_SOURCES)}")
        if self.event_type not in VALID_TYPES:
            raise EventValidationError(f"event_type must be one of {sorted(VALID_TYPES)}")
        try:
            datetime.fromisoformat(self.event_ts)
        except (TypeError, ValueError) as exc:
            raise EventValidationError(f"event_ts is not ISO-8601: {self.event_ts!r}") from exc
        if self.event_type == "order" and self.amount < 0:
            raise EventValidationError("order amount must be non-negative")
        if self.event_type == "return" and self.amount > 0:
            raise EventValidationError("return amount must be non-positive")
        if self.n_items < 0:
            raise EventValidationError("n_items must be non-negative")
        return self

    @classmethod
    def from_dict(cls, d: dict) -> "OrderEvent":
        try:
            return cls(
                event_id=str(d["event_id"]), source=str(d["source"]), event_type=str(d["event_type"]),
                event_ts=str(d["event_ts"]), customer_ref=str(d.get("customer_ref") or "anonymous"),
                country=str(d.get("country") or "Unknown"), amount=float(d["amount"]),
                n_items=int(d.get("n_items", 0)), seq=int(d.get("seq", 0)),
            ).validate()
        except (KeyError, TypeError, ValueError) as exc:
            if isinstance(exc, EventValidationError):
                raise
            raise EventValidationError(f"Malformed event: {exc}") from exc

    def to_dict(self) -> dict:
        return asdict(self)


def pseudonymise(identifier: str, salt: str) -> str:
    """One-way pseudonymous reference (salted SHA-256, truncated)."""
    return "C-" + hashlib.sha256(f"{salt}:{identifier}".encode()).hexdigest()[:10]
