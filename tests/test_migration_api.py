"""Contract checks against the ORM and real application lifecycle."""

import json
import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from splitlab.api import create_app
from splitlab.migrate import LEGACY, SCHEMA_FILE, migrate, schema


def test_v1_matches_fresh_installation(tmp_path):
    path = tmp_path / "fresh.sqlite3"
    with TestClient(create_app(path)) as client:
        assert client.get("/api/health").status_code == 200
    with closing(sqlite3.connect(path)) as db:
        assert schema(db) == json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
        assert db.execute("PRAGMA user_version").fetchone() == (0,)


def test_migrated_events_remain_writable(tmp_path):
    source = tmp_path / "old.sqlite3"
    target = tmp_path / "v1.sqlite3"
    with closing(sqlite3.connect(source)) as db:
        db.execute(LEGACY)
        db.execute("INSERT INTO demo_events VALUES (7, '2026-01-01', 'assessment', 'ok')")
        db.commit()
    migrate(source, target)
    with TestClient(create_app(target)) as client:
        assert client.get("/api/metrics").json()["total_events"] == 1
        result = client.post("/api/simulate", json={
            "purchase_amount": 4000, "first_payment_date": "2026-12-01",
            "late_days": [0, 0, 0, 0],
        })
        assert result.status_code == 200
    with TestClient(create_app(target)) as client:
        assert client.get("/api/metrics").json()["total_events"] == 2
    with closing(sqlite3.connect(target)) as db:
        assert db.execute("SELECT id FROM demo_events ORDER BY id").fetchall() == [(7,), (8,)]
        assert db.execute("PRAGMA user_version").fetchone() == (1,)


@pytest.mark.parametrize("version", [1, 2])
def test_app_rejects_bad_schema_before_orm(tmp_path, version):
    path = tmp_path / "unrecognized.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        db.execute(LEGACY)
        db.execute(f"PRAGMA user_version={version}")
    before = path.read_bytes()
    with pytest.raises(ValueError), TestClient(create_app(path)):
        pytest.fail("unexpected startup")
    assert path.read_bytes() == before
