"""Backup safety checks using only the Python standard library."""

import hashlib
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from splitlab.backup import TABLES, backup, restore


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.live = self.root / "live #1.sqlite3"
        self.snapshot = self.root / "copies" / "snapshot.sqlite3"
        self.target = self.root / "restored.sqlite3"
        self.db = sqlite3.connect(self.live)
        self.addCleanup(self.db.close)
        self.db.execute("PRAGMA journal_mode=WAL")
        for table in sorted(TABLES):
            self.db.execute(f'CREATE TABLE "{table}" (id INTEGER PRIMARY KEY)')
        self.db.execute("INSERT INTO users VALUES (1)")
        self.db.commit()

    def test_isolated_wal_snapshot(self):
        self.db.execute("INSERT INTO users VALUES (2)")
        digest = backup(self.live, self.snapshot)
        self.db.commit()
        self.assertEqual(digest, hashlib.sha256(self.snapshot.read_bytes()).hexdigest())
        if os.name == "posix":
            self.assertEqual(self.snapshot.stat().st_mode & 0o077, 0)
        restore(self.snapshot, self.target, digest)
        with closing(sqlite3.connect(self.target)) as restored:
            self.assertEqual(restored.execute("SELECT * FROM users").fetchall(), [(1,)])
        self.assertEqual(self.db.execute("SELECT count(*) FROM users").fetchone(), (2,))

    def test_no_overwrite(self):
        digest = backup(self.live, self.snapshot)
        with self.assertRaises(FileExistsError):
            backup(self.live, self.snapshot)
        with self.assertRaises(FileExistsError):
            restore(self.snapshot, self.live, digest)
        Path(str(self.target) + "-wal").touch()
        with self.assertRaises(ValueError):
            restore(self.snapshot, self.target, digest)
        self.assertFalse(self.target.exists())

    def test_reject_corruption(self):
        digest = backup(self.live, self.snapshot)
        self.snapshot.write_bytes(b"damaged")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            restore(self.snapshot, self.target, digest)
        with self.assertRaises(sqlite3.DatabaseError):
            restore(self.snapshot, self.target, hashlib.sha256(b"damaged").hexdigest())
        self.assertFalse(self.target.exists())

    def test_missing_or_unrelated_source(self):
        with self.assertRaises(FileNotFoundError):
            backup(self.target, self.snapshot)
        self.assertFalse(self.target.exists())
        self.target.touch()
        with self.assertRaises(ValueError):
            backup(self.target, self.snapshot)
        self.assertFalse(self.snapshot.exists())

    def test_broken_relations(self):
        self.db.execute("CREATE TABLE child (parent INTEGER REFERENCES users(id))")
        self.db.execute("INSERT INTO child VALUES (99)")
        self.db.commit()
        with self.assertRaisesRegex(ValueError, "foreign keys"):
            backup(self.live, self.snapshot)
        self.assertEqual(list(self.snapshot.parent.iterdir()), [])
