"""The legacy rehearsal must leave the standalone source untouched."""

import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def run_trial(source):
    return subprocess.run(
        [sys.executable, "scripts/rehearse_legacy.py", str(source)],
        cwd=ROOT, timeout=60, capture_output=True, text=True,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src"),
             "SPLITLAB_BACKUP_DIR": str(source.parent),
             "SPLITLAB_RESTIC_REPOSITORY": "invalid"},
    )


@pytest.mark.parametrize("extra", ["", "PRAGMA user_version=9", "CREATE TABLE users(id INTEGER)",
                                   "ALTER TABLE demo_events ADD COLUMN extra TEXT"])
def test_rehearsal_preserves_original(tmp_path, extra):
    source = tmp_path / "legacy #1.sqlite3"
    with closing(sqlite3.connect(source)) as db:
        db.execute("""CREATE TABLE demo_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
            event_type TEXT NOT NULL, outcome TEXT NOT NULL DEFAULT ''
        )""")
        db.executemany("INSERT INTO demo_events VALUES (?, ?, ?, ?)", [
            (1, "2026-01-01T10:00:00+00:00", "assessment", "synthetic-marker"),
            (3, "2026-01-02T10:00:00+00:00", "simulation", "done"),
        ])
        if extra:
            db.execute(extra)
        db.commit()
    before = source.read_bytes()
    result = run_trial(source)
    if extra:
        assert result.returncode == 1 and "Legacy rehearsal failed" in result.stderr
    else:
        assert result.returncode == 0, result.stderr
        assert "Verified 2 legacy events" in result.stdout
    assert "synthetic-marker" not in result.stdout + result.stderr
    assert source.read_bytes() == before
    assert list(tmp_path.iterdir()) == [source]
