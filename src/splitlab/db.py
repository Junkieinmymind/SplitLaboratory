"""Database configuration helpers for Tortoise ORM."""

from __future__ import annotations

from pathlib import Path
from typing import Any


def build_tortoise_config(database_path: Path) -> dict[str, Any]:
    """Build an isolated SQLite configuration for an app or test instance."""
    path = database_path.expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)

    return {
        "connections": {
            "default": {
                "engine": "tortoise.backends.sqlite",
                "credentials": {
                    "file_path": str(path),
                    "journal_mode": "WAL",
                    "foreign_keys": "ON",
                    "busy_timeout": 5000,
                },
            }
        },
        "apps": {
            "models": {
                "models": ["splitlab.models"],
                "default_connection": "default",
            }
        },
    }
