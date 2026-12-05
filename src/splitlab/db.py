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
                "credentials": {"file_path": str(path)},
            }
        },
        "apps": {
            "models": {
                "models": ["splitlab.models"],
                "default_connection": "default",
            }
        },
    }
