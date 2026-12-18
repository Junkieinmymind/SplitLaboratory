import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_ledger.py"


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "copy #1.db"

    def verify(self, count, errors):
        before = self.path.read_bytes() if self.path.exists() else None
        result = subprocess.run([sys.executable, SCRIPT, self.path], capture_output=True, text=True)
        self.assertEqual(result.returncode, int(bool(errors)))
        self.assertEqual(result.stdout.strip(), f"wallets={count} errors={errors}")
        self.assertEqual(result.stderr, "")
        self.assertEqual(self.path.read_bytes() if self.path.exists() else None, before)

    def test_missing(self):
        self.verify(0, 1)

    def test_reconcile(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                CREATE TABLE wallets(wallet_id TEXT PRIMARY KEY, balance_minor INTEGER);
                CREATE TABLE wallet_transactions(wallet_id TEXT, amount_minor INTEGER);
                INSERT INTO wallets VALUES ('a', 750), ('b', 0);
                INSERT INTO wallet_transactions VALUES ('a', 1000), ('a', -250);
            """)
            self.verify(2, 0)
            db.executescript("UPDATE wallets SET balance_minor=749 WHERE wallet_id='a';")
            self.verify(2, 1)
            db.executescript("UPDATE wallets SET balance_minor=1 WHERE wallet_id='b';")
            self.verify(2, 2)
            db.executescript("INSERT INTO wallet_transactions VALUES ('missing', 1);")
            self.verify(2, 3)
            db.executescript("INSERT INTO wallet_transactions VALUES ('b', 0.5);")
            self.verify(2, 4)
