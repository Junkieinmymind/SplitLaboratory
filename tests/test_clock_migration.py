"""SQLite extension checks independent of FastAPI and the ORM."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from splitlab.migrate import CLOCK_V1, LEGACY, migrate, needs_schema_creation, schema


class ClockMigrationTests(unittest.TestCase):
    def test_v1_copy_extension_and_replay(self):
        with tempfile.TemporaryDirectory() as directory:
            source, core, target, replay = (Path(directory) / f"{n}.sqlite3" for n in range(4))
            with closing(sqlite3.connect(source)) as db, db:
                db.execute(LEGACY)
                db.execute("INSERT INTO demo_events VALUES(4,'2026-01-01','simulation','ok')")
            migrate(source, core)
            before = core.read_bytes()
            migrate(core, target, with_clock=True)
            self.assertEqual(core.read_bytes(), before)
            with closing(sqlite3.connect(target)) as db, db:
                db.execute("PRAGMA foreign_keys=ON")
                self.assertEqual(schema(db, include_extensions=True)["personal_clocks_v1"], CLOCK_V1)
                stamp = "2026-01-01 10:00:00+00:00"
                db.execute("INSERT INTO users VALUES('u','demo','unused','user',NULL,1,?,?,1)",
                           (stamp, stamp))
                sql = "INSERT INTO personal_clocks_v1 VALUES(?, '2026-01-08', 2, ?, ?)"
                db.execute(sql, ("c", stamp, "u"))
                for user in ("u", "missing"):
                    with self.assertRaises(sqlite3.IntegrityError):
                        db.execute(sql, ("c2", stamp, user))
            migrate(target, replay, with_clock=True)
            self.assertFalse(needs_schema_creation(replay))
            with closing(sqlite3.connect(replay)) as db:
                self.assertEqual(db.execute("SELECT id FROM demo_events").fetchall(), [(4,)])
                self.assertEqual(db.execute("SELECT today,version FROM personal_clocks_v1").fetchall(),
                                 [("2026-01-08", 2)])
                db.execute("ALTER TABLE personal_clocks_v1 ADD COLUMN unexpected INT")
            with self.assertRaises(ValueError):
                needs_schema_creation(replay)
