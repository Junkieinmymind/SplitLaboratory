"""Portable SQLite v1 checks without an ORM dependency."""

import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from splitlab.migrate import LEGACY, SCHEMA_FILE, migrate, needs_schema_creation, schema


class MigrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.legacy = self.root / "старые события #1.sqlite3"
        self.target = self.root / "v1.sqlite3"
        with closing(sqlite3.connect(self.legacy)) as db:
            db.execute(LEGACY)
            db.execute("INSERT INTO demo_events VALUES (9, '2026-12-01', 'assessment', 'ok')")
            db.commit()

    def test_preserve_old_events_and_repeat(self):
        before = self.legacy.read_bytes()
        self.assertTrue(needs_schema_creation(self.legacy))
        digest = migrate(self.legacy, self.target)
        self.assertEqual(hashlib.sha256(self.target.read_bytes()).hexdigest(), digest)
        self.assertEqual(before, self.legacy.read_bytes())
        again = self.root / "again.sqlite3"
        migrate(self.target, again)
        for path in (self.target, again):
            self.assertFalse(needs_schema_creation(path))
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (1,))
                self.assertEqual(db.execute("SELECT * FROM demo_events").fetchall(),
                                 [(9, "2026-12-01", "assessment", "ok")])
                self.assertEqual(set(schema(db)), set(json.loads(SCHEMA_FILE.read_text("utf-8"))))

    def test_reject_future_version(self):
        with closing(sqlite3.connect(self.legacy)) as db:
            db.execute("PRAGMA user_version=2")
        with self.assertRaises(ValueError):
            needs_schema_creation(self.legacy)
        with self.assertRaises(ValueError):
            migrate(self.legacy, self.target)
        self.assertFalse(self.target.exists())

    def test_reject_partial_or_modified_schema(self):
        with closing(sqlite3.connect(self.legacy)) as db:
            db.execute("CREATE TABLE users (id INTEGER)")
        with self.assertRaises(ValueError):
            migrate(self.legacy, self.target)
        self.assertFalse(self.target.exists())
        with closing(sqlite3.connect(self.legacy)) as db:
            db.execute("PRAGMA user_version=1")
        with self.assertRaises(ValueError):
            needs_schema_creation(self.legacy)

    def test_reject_overwrite_and_sidecars(self):
        with self.assertRaises(FileExistsError):
            migrate(self.legacy, self.legacy)
        for path in (self.target, self.legacy):
            journal = Path(str(path) + "-wal")
            journal.touch()
            with self.assertRaises(ValueError):
                migrate(self.legacy, self.target)
            journal.unlink()
        self.assertFalse(self.target.exists())

    def test_trigger_never_copied(self):
        with closing(sqlite3.connect(self.legacy)) as db:
            db.execute("CREATE TRIGGER unexpected AFTER INSERT ON demo_events BEGIN SELECT 1; END")
        with self.assertRaises(ValueError):
            migrate(self.legacy, self.target)
        self.assertFalse(self.target.exists())
