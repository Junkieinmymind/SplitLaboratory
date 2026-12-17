"""Offline v1 preservation checks using only synthetic rows and the standard library."""

import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from splitlab.migrate import LEGACY, SCHEMA_FILE, migrate, needs_schema_creation


class BackendPreservationTests(unittest.TestCase):
    def test_nonempty_wallet_and_legacy_events_survive_two_copies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, first, second = (root / f"{n}.sqlite3" for n in range(3))
            with closing(sqlite3.connect(source)) as db, db:
                db.execute("PRAGMA foreign_keys=ON")
                db.execute(LEGACY)
                for name, sql in json.loads(SCHEMA_FILE.read_text(encoding="utf-8")).items():
                    if name != "demo_events":
                        db.execute(sql)
                stamp = "2026-01-01 10:00:00+00:00"
                db.execute("INSERT INTO demo_events VALUES(9, ?, 'simulation', 'ok')", (stamp,))
                db.execute(
                    "INSERT INTO users(user_id, username, password_hash, role, is_active, "
                    "created_at, updated_at, version) VALUES('u', 'synthetic', 'unused', "
                    "'user', 1, ?, ?, 1)", (stamp, stamp)
                )
                db.execute(
                    "INSERT INTO wallets(wallet_id, balance_minor, created_at, updated_at, "
                    "version, user_id) VALUES('w', 101, ?, ?, 2, 'u')", (stamp, stamp)
                )
                db.execute(
                    "INSERT INTO wallet_transactions(tx_id, kind, amount_minor, idempotency_key, "
                    "created_at, wallet_id) VALUES('t', 'topup', 101, 'unique', ?, 'w')", (stamp,)
                )

            def rows(path):
                with closing(sqlite3.connect(path)) as db:
                    self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
                    self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
                    return [db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
                            for table in ("demo_events", "users", "wallets", "wallet_transactions")]

            expected = rows(source)
            for original, copy in ((source, first), (first, second)):
                before = original.read_bytes()
                migrate(original, copy)
                self.assertEqual(original.read_bytes(), before)
                self.assertFalse(needs_schema_creation(copy))
                self.assertEqual(rows(copy), expected)
                with closing(sqlite3.connect(copy)) as db:
                    self.assertEqual(db.execute("PRAGMA user_version").fetchone(), (1,))
                    with self.assertRaises(sqlite3.IntegrityError):
                        db.execute(
                            "INSERT INTO wallet_transactions(tx_id, kind, amount_minor, "
                            "idempotency_key, created_at, wallet_id) "
                            "VALUES('t2', 'topup', 101, 'unique', ?, 'w')", (stamp,)
                        )
