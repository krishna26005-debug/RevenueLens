"""Where live-demo stores live. Writable temp location by default (hosting
filesystems are often read-only or ephemeral); override with REVENUELENS_LIVE_DIR."""
from __future__ import annotations

import os
import re
import tempfile
import time
from pathlib import Path


def live_dir() -> Path:
    d = Path(os.environ.get("REVENUELENS_LIVE_DIR") or Path(tempfile.gettempdir()) / "revenuelens_live")
    d.mkdir(parents=True, exist_ok=True)
    return d


def stream_path(stream: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", stream or ""):
        raise ValueError("stream name must be 1-40 letters, digits, '-' or '_'")
    return live_dir() / f"stream_{stream}.sqlite3"


def cleanup_old_streams(max_age_hours: float = 24, keep: tuple[str, ...] = ("webhook",)) -> int:
    """Delete stale per-visitor stores so a public deployment does not fill its disk."""
    cutoff, removed = time.time() - max_age_hours * 3600, 0
    for p in live_dir().glob("stream_*.sqlite3*"):
        name = p.name.split(".")[0].removeprefix("stream_")
        if name not in keep and p.stat().st_mtime < cutoff:
            try:
                p.unlink()
                removed += 1
            except OSError:
                pass
    return removed
