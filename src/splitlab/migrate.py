"""Offline baseline migration. Never run DDL against the source database."""

import argparse
import json
import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from splitlab.backup import _check_path, _digest, _validate

SCHEMA_FILE = Path(__file__).with_name("data") / "schema_v1.json"
LEGACY = """CREATE TABLE demo_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    event_type TEXT NOT NULL,
    outcome TEXT NOT NULL DEFAULT ''
)"""


# Separate, additive extension. Never rewrite the frozen core schema_v1.json.
CLOCK_V1 = """CREATE TABLE "personal_clocks_v1" (
    "clock_id" VARCHAR(36) NOT NULL PRIMARY KEY,
    "today" DATE NOT NULL,
    "version" INT NOT NULL,
    "updated_at" TIMESTAMP NOT NULL,
    "user_id" VARCHAR(36) NOT NULL UNIQUE REFERENCES "users" ("user_id") ON DELETE RESTRICT
)"""


def schema(db, *, include_extensions=False):
    """Read the core schema, validating the exact SQL of any clock extension."""
    if db.execute("SELECT 1 FROM sqlite_schema WHERE type IN ('trigger','view')").fetchone():
        raise ValueError("Unexpected views or triggers")
    actual = dict(db.execute(
        "SELECT name, sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*' "
        "AND sql IS NOT NULL ORDER BY type DESC, name"
    ))
    if "personal_clocks_v1" in actual:
        if actual["personal_clocks_v1"] != CLOCK_V1:
            raise ValueError("Unexpected personal clock schema")
        if not include_extensions:
            del actual["personal_clocks_v1"]
    return actual


def _legacy(sql):
    return " ".join(sql.split()) == " ".join(LEGACY.split())


def _check_v1(actual, baseline):
    expected = baseline.copy()
    if _legacy(actual.get("demo_events", "")):
        # SQLite TEXT from the first demo remains readable by the current ORM.
        expected["demo_events"] = actual["demo_events"]
    if actual != expected:
        raise ValueError("Database does not match the v1 baseline")


def needs_schema_creation(path: Path) -> bool:
    """Keep automatic initialization for version zero only."""
    path = path.expanduser()
    if not path.exists():
        return True
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            row = db.execute("SELECT sql FROM sqlite_schema WHERE name='personal_clocks_v1'").fetchone()
            if row and row[0] != CLOCK_V1:
                raise ValueError("Unexpected personal clock schema")
            return True
        if version != 1:
            raise ValueError("Unsupported SplitLab schema version")
        _check_v1(schema(db), json.loads(SCHEMA_FILE.read_text(encoding="utf-8")))
        return False


def _upgrade(db, *, with_clock=False):
    baseline = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("BEGIN IMMEDIATE")
    with db:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, 1):
            raise ValueError("Unsupported SplitLab schema version")
        actual = schema(db, include_extensions=True)
        if version == 0 and set(actual) == {"demo_events"}:
            if not _legacy(actual["demo_events"]):
                raise ValueError("Unexpected legacy table")
            for name, statement in baseline.items():
                if name != "demo_events":
                    db.execute(statement)
        _check_v1(schema(db), baseline)
        if with_clock and "personal_clocks_v1" not in actual:
            db.execute(CLOCK_V1)
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Broken foreign keys")
        if version == 0:
            db.execute("PRAGMA user_version=1")


def migrate(source: Path, target: Path, *, with_clock: bool = False) -> str:
    """Migrate an offline standalone copy to a new file, returning its SHA-256."""
    source = source.expanduser().resolve(strict=True)
    target = target.expanduser().absolute()
    if not source.is_file() or target.suffix != ".sqlite3":
        raise ValueError("Expected standalone source and new .sqlite3 destination")
    if os.path.lexists(target):
        raise FileExistsError(target)
    _check_path(source)
    _check_path(target)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        stage = Path(temp) / "migration.sqlite3"
        stage.touch(mode=0o600)
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro&immutable=1", uri=True)) as old:
            with closing(sqlite3.connect(stage)) as db:
                old.backup(db)
                db.execute("PRAGMA journal_mode=DELETE")
                _upgrade(db, with_clock=with_clock)
        _check_path(stage)
        _validate(stage)
        digest = _digest(stage)
        with stage.open("rb+") as stream:
            os.fsync(stream.fileno())
        _check_path(target)
        os.link(stage, target)
    return digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--with-clock", action="store_true", help="Add personal calendar v1")
    args = parser.parse_args()
    try:
        print(migrate(args.source, args.destination, with_clock=args.with_clock))
    except (OSError, sqlite3.Error, ValueError) as error:
        parser.exit(1, f"Migration failed: {error}\n")


if __name__ == "__main__":
    main()
