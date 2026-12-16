"""Check daily rotation against an isolated SQLite source."""

import asyncio
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from splitlab import daily_backup as daily
from splitlab.backup import TABLES, restore


class DailyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / "source.sqlite3"
        self.today = date(2026, 12, 31)
        with closing(sqlite3.connect(self.source)) as db:
            for name in TABLES:
                db.execute(f'CREATE TABLE "{name}" (id INTEGER PRIMARY KEY)')
            db.execute("INSERT INTO users VALUES (42)")
            db.commit()

    def run_day(self, offset=0):
        return daily.run_daily(self.source, self.root, self.today + timedelta(days=offset))

    def test_offsite_failure_retains_current_copy_for_retry(self):
        with patch.dict(os.environ, SPLITLAB_RESTIC_REPOSITORY="bad"):
            with self.assertRaises(ValueError):
                self.run_day()
        snapshot, = (self.root / "splitlab-daily").glob("*.sqlite3")
        self.assertTrue(self.run_day().samefile(snapshot))

    def test_restart_and_recovery(self):
        snapshot = self.run_day()
        self.assertTrue(self.run_day().samefile(snapshot))
        target = self.root / "restored.sqlite3"
        restore(snapshot, target, snapshot.stem[-64:])
        with closing(sqlite3.connect(target)) as db:
            self.assertEqual(db.execute("SELECT id FROM users").fetchall(), [(42,)])
        self.assertEqual(list(snapshot.parent.iterdir()), [snapshot])

    def test_rotation_only_after_success(self):
        copies = [self.run_day(i) for i in range(7)]
        manual = copies[0].parent / "manual.sqlite3"
        manual.write_bytes(b"keep")
        with patch.object(daily, "restore", side_effect=OSError):
            with self.assertRaises(OSError):
                self.run_day(7)
        self.assertEqual(set(manual.parent.iterdir()), {*copies, manual})
        newest = self.run_day(7)
        self.assertEqual(set(manual.parent.iterdir()), {*copies[1:], manual, newest})

    def test_corruption_does_not_count_toward_retention(self):
        copies = [self.run_day(i) for i in range(7)]
        copies[-1].write_bytes(b"broken")
        self.run_day(7)
        self.assertTrue(all(p.exists() for p in copies))
        self.assertNotEqual(self.run_day(7).read_bytes(), b"broken")

    def test_same_day_corruption(self):
        first = self.run_day()
        first.write_bytes(b"broken")
        second = self.run_day()
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_bytes(), b"broken")

    def test_no_missing_mount_or_live_source_in_managed_folder(self):
        with self.assertRaises(FileNotFoundError):
            daily.run_daily(self.source, self.root / "missing", self.today)
        with self.assertRaises(ValueError):
            daily.run_daily(self.run_day(), self.root, self.today)

    def test_opt_in_and_graceful_stop(self):
        async def exercise():
            with patch.dict(os.environ, SPLITLAB_BACKUP_DIR=""):
                async with daily.daily_backups(self.source):
                    self.assertFalse((self.root / "splitlab-daily").exists())
            with patch.dict(os.environ, SPLITLAB_BACKUP_DIR=str(self.root)):
                async with daily.daily_backups(self.source):
                    await asyncio.sleep(0)
            self.assertEqual(len(list((self.root / "splitlab-daily").glob("*.sqlite3"))), 1)

        asyncio.run(exercise())

    def test_worker_retries_after_storage_failure(self):
        async def exercise():
            stop = asyncio.Event()
            attempts = []

            def attempt(*args):
                attempts.append(args)
                if len(attempts) == 1:
                    raise OSError("sensitive path")
                return self.source

            async def fast_wait(waiter, timeout):
                waiter.close()
                self.assertEqual(timeout, 300)
                if len(attempts) >= 2:
                    stop.set()

            with patch.object(daily, "run_daily", attempt), patch.object(
                asyncio, "wait_for", fast_wait
            ), self.assertLogs("splitlab.daily_backup", level="ERROR") as logs:
                await daily._worker(self.source, self.root, stop)
            self.assertEqual(len(attempts), 2)
            self.assertNotIn("sensitive path", str(logs.output))

        asyncio.run(exercise())
