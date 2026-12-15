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
