"""Privacy-minimal SQLite event counters; raw application inputs are never stored."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


class EventStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS demo_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    outcome TEXT NOT NULL DEFAULT ''
                )"""
            )

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=5)
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            yield connection
            connection.commit()
        finally:
            connection.close()

    def record(self, event_type: str, outcome: str = "") -> None:
        timestamp = datetime.now(timezone.utc).isoformat()
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO demo_events(created_at, event_type, outcome) VALUES (?, ?, ?)",
                (timestamp, event_type, outcome),
            )

    def metrics(self) -> dict[str, int]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT event_type, COUNT(*) FROM demo_events GROUP BY event_type"
            ).fetchall()
        counts = {event_type: count for event_type, count in rows}
        return {
            "assessments": counts.get("assessment", 0),
            "simulations": counts.get("simulation", 0),
            "total_events": sum(counts.values()),
        }
