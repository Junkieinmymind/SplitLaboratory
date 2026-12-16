"""Verify that the API seeds SQLite before starting daily snapshots."""

import sqlite3
import time
from contextlib import closing

from fastapi.testclient import TestClient

from splitlab.api import create_app
from splitlab.backup import restore


def test_daily_snapshot_on_startup(tmp_path, monkeypatch):
    monkeypatch.setenv("SPLITLAB_BACKUP_DIR", str(tmp_path))
    app = create_app(tmp_path / "live.sqlite3", auth_secret_key="synthetic-demo-secret" * 3)
    folder = tmp_path / "splitlab-daily"
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        for _ in range(100):
            if list(folder.glob("*.sqlite3")):
                break
            time.sleep(0.05)
    snapshot, = folder.glob("*.sqlite3")
    recovered = tmp_path / "recovered.sqlite3"
    restore(snapshot, recovered, snapshot.stem[-64:])
    with closing(sqlite3.connect(recovered)) as db:
        assert db.execute("SELECT COUNT(*) FROM products").fetchone()[0] > 0
