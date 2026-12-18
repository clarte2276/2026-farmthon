"""Optional persistent UTC-day quota for paid OpenRouter calls."""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone


class OpenRouterQuotaExceeded(RuntimeError):
    pass


def reserve_openrouter_call() -> None:
    """Reserve an attempt before calling the provider, including attempts that fail."""
    raw_limit = os.getenv("OPENROUTER_DAILY_CALL_LIMIT")
    if raw_limit is None:
        return
    limit = int(raw_limit)
    if limit <= 0:
        raise OpenRouterQuotaExceeded("OpenRouter calls are disabled by the daily quota.")
    path = os.getenv("OPENROUTER_QUOTA_PATH")
    if not path:
        raise RuntimeError("OPENROUTER_QUOTA_PATH is required with a daily call limit.")

    today = datetime.now(timezone.utc).date().isoformat()
    with closing(sqlite3.connect(path, timeout=2.0)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS daily_calls (day TEXT PRIMARY KEY, calls INTEGER NOT NULL)")
        db.execute("DELETE FROM daily_calls WHERE day < ?", (today,))
        changed = db.execute(
            "INSERT INTO daily_calls (day, calls) VALUES (?, 1) "
            "ON CONFLICT(day) DO UPDATE SET calls = calls + 1 WHERE calls < ?",
            (today, limit),
        ).rowcount
        if changed != 1:
            raise OpenRouterQuotaExceeded("The shared OpenRouter daily call limit has been reached.")
