"""Rehearse upgrading a standalone, offline demo_events database on a temporary copy."""

import argparse
import hashlib
import json
import os
import secrets
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from splitlab.backup import TABLES, _check_path, backup, restore


def event_signature(db):
    digest = hashlib.sha256()
    count = 0
    for row in db.execute("SELECT id, created_at, event_type, outcome FROM demo_events ORDER BY id"):
        digest.update(json.dumps(row, separators=(",", ":")).encode())
        count += 1
    return count, digest.digest()


def tables(db):
    return {row[0] for row in db.execute(
        "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT GLOB 'sqlite_*'"
    )}


def inspect_legacy(db):
    if db.execute("PRAGMA user_version").fetchone()[0] or tables(db) != {"demo_events"}:
        raise ValueError("Expected only the unversioned legacy event table")
    if db.execute("SELECT 1 FROM sqlite_schema WHERE type IN ('trigger','view')").fetchone():
        raise ValueError("Unexpected view or trigger")
    columns = [row[1:4] + (row[5],) for row in db.execute("PRAGMA table_xinfo(demo_events)")]
    if columns != [
        ("id", "INTEGER", 0, 1),
        ("created_at", "TEXT", 1, 0),
        ("event_type", "TEXT", 1, 0),
        ("outcome", "TEXT", 1, 0),
    ]:
        raise ValueError("Unexpected legacy columns")
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise ValueError("Damaged legacy database")
    return event_signature(db)


def rehearse(source: Path, folder: Path):
    from fastapi.testclient import TestClient

    from splitlab.api import create_app

    source = source.expanduser().resolve(strict=True)
    _check_path(source)
    candidate = folder / "candidate.sqlite3"
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro&immutable=1", uri=True)) as old:
        expected = inspect_legacy(old)
        with closing(sqlite3.connect(candidate)) as dest:
            old.backup(dest)
    key = secrets.token_urlsafe(32)
    schema = None
    for path in (candidate, folder / "restarted.sqlite3"):
        if path != candidate:
            snapshot = folder / "snapshot.sqlite3"
            restore(snapshot, path, backup(candidate, snapshot))
        with TestClient(create_app(path, auth_secret_key=key)) as client:
            response = client.get("/api/metrics")
            if response.status_code != 200 or response.json()["total_events"] != expected[0]:
                raise ValueError("Event count mismatch")
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            actual_tables = tables(db)
            allowed = TABLES | {"personal_clocks_v1"}
            if not (TABLES <= actual_tables <= allowed) or event_signature(db) != expected:
                raise ValueError("Unexpected schema or changed events")
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Broken foreign keys")
            current = db.execute(
                "SELECT type, name, sql FROM sqlite_schema ORDER BY type, name"
            ).fetchall()
            if schema is not None and current != schema:
                raise ValueError("Schema changed on restart")
            schema = current
    return expected[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        # This is a standalone CLI. Never start the archive worker on the trial copy.
        os.environ.update(SPLITLAB_BACKUP_DIR="", SPLITLAB_RESTIC_REPOSITORY="",
                          TELEGRAM_BOT_TOKEN="", SPLITLAB_ENV="development",
                          SPLITLAB_DB_PATH=str(Path(temp) / "unused.sqlite3"))
        try:
            count = rehearse(args.source, Path(temp))
        except (ValueError, sqlite3.Error, OSError) as exc:
            parser.exit(1, f"Legacy rehearsal failed ({type(exc).__name__})\n")
    print(f"Verified {count} legacy events across upgrade, recovery and restart")


if __name__ == "__main__":
    main()
