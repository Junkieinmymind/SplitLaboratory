"""Exercise the built image against the isolated CI S3 emulator over TLS."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from datetime import date
from pathlib import Path

from splitlab import offsite
from splitlab.backup import TABLES
from splitlab.daily_backup import run_daily


def main():
    os.environ.update(
        SPLITLAB_RESTIC_REPOSITORY="s3:https://127.0.0.1:5009/splitlab-ci/archive",
        RESTIC_PASSWORD="ci-only-synthetic-archive",
        AWS_ACCESS_KEY_ID="test",
        AWS_SECRET_ACCESS_KEY="test",
        AWS_DEFAULT_REGION="us-east-1",
        SSL_CERT_FILE="/tmp/splitlab-ca.pem",
    )
    env = offsite.environment()
    subprocess.run(["restic", "init"], env=env, check=True, timeout=60)
    with tempfile.TemporaryDirectory() as volume:
        source = Path(volume) / "events.sqlite3"
        with closing(sqlite3.connect(source)) as db:
            for name in sorted(TABLES):
                db.execute(f'CREATE TABLE "{name}" (id INTEGER PRIMARY KEY)')
            db.execute("INSERT INTO users VALUES (42)")
            db.commit()
        snapshot = run_daily(source, Path(volume), date(2026, 12, 16))
        assert run_daily(source, Path(volume), date(2026, 12, 16)) == snapshot
    assert not source.exists() and not snapshot.exists()
    entries = json.loads(offsite._call(env, "snapshots", "--json"))
    assert len(entries) == 1
    entry, = entries
    digest = entry["tags"][0][-64:]
    with tempfile.TemporaryDirectory() as fresh:
        target = Path(fresh) / "new.sqlite3"
        subprocess.run(
            [sys.executable, "-m", "splitlab.offsite", entry["id"], str(target),
             "--sha256", digest], check=True, timeout=120,
        )
        with closing(sqlite3.connect(target)) as db:
            assert db.execute("SELECT id FROM users").fetchall() == [(42,)]
    print("S3 recovery passed after loss of source and local snapshots, no duplicate on retry")


if __name__ == "__main__":
    main()
