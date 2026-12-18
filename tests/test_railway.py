import runpy
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
configure = runpy.run_path(str(ROOT / "scripts/railway_start.py"))["configure"]


def test_railway_api_first():
    deploy = tomllib.loads((ROOT / "railway.toml").read_text())["deploy"]
    assert deploy["numReplicas"] == 1
    assert deploy["healthcheckPath"] == "/api/health"
    env = {"RAILWAY_VOLUME_MOUNT_PATH": "/data", "PORT": "8123"}
    assert configure(env) == ["--container", "--port", "8123"]
    assert env["SPLITLAB_ENV"] == "production"
    assert env["SPLITLAB_DB_PATH"] == "/data/splitlab/events.sqlite3"


def test_railway_requires_storage_and_telegram_origin():
    with pytest.raises(SystemExit, match="volume"):
        configure({})
    env = {"RAILWAY_VOLUME_MOUNT_PATH": "/data", "TELEGRAM_BOT_TOKEN": "fixture"}
    with pytest.raises(SystemExit, match="domain"):
        configure(env)
    env["RAILWAY_PUBLIC_DOMAIN"] = "demo.example.org"
    assert configure(env) == ["--container", "--port", "8000", "--telegram"]
    assert env["TELEGRAM_WEBAPP_URL"] == "https://demo.example.org"
    env["TELEGRAM_WEBAPP_URL"] = "https://custom.example.org"
    configure(env)
    assert env["TELEGRAM_WEBAPP_URL"] == "https://custom.example.org"


def test_snapshot_before_restart(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from splitlab.api import create_app
    from splitlab.backup import restore

    monkeypatch.delenv("SPLITLAB_BACKUP_DIR", raising=False)
    monkeypatch.delenv("SPLITLAB_RESTIC_REPOSITORY", raising=False)
    prepare = configure.__globals__["prepare_copies"]
    prepare(tmp_path)
    source = tmp_path / "events.sqlite3"
    assert not source.exists()
    with TestClient(create_app(source, auth_secret_key="a" * 48)) as client:
        assert client.get("/favicon.ico").headers["content-type"] == "image/svg+xml"
    prepare(tmp_path)
    prepare(tmp_path)
    snapshot, = (tmp_path / "copies" / "splitlab-daily").glob("*.sqlite3")
    restore(snapshot, tmp_path / "recovered.sqlite3", snapshot.stem[-64:])


def test_refuse_backup_symlink(tmp_path):
    try:
        (tmp_path / "copies").symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        pytest.skip("Symlink creation unavailable")
    with pytest.raises(SystemExit, match="Unsafe"):
        configure.__globals__["prepare_copies"](tmp_path)
