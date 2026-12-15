import os

import pytest

from splitlab.__main__ import configure


def test_local_start_uses_temporary_key(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SPLITLAB_ENV", "development")
    monkeypatch.setenv("AUTH_JWT_SECRET", "")
    configure()
    first = os.environ["AUTH_JWT_SECRET"]
    assert len(first) >= 32
    monkeypatch.setenv("AUTH_JWT_SECRET", "")
    configure()
    assert first != os.environ["AUTH_JWT_SECRET"]
    assert not (tmp_path / ".env").exists()


@pytest.mark.parametrize("env,telegram", [("production", False), ("development", True)])
def test_no_temporary_key_for_public_launch(tmp_path, monkeypatch, env, telegram):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SPLITLAB_ENV", env)
    monkeypatch.setenv("AUTH_JWT_SECRET", "")
    with pytest.raises(SystemExit, match="AUTH_JWT_SECRET"):
        configure(telegram)


def test_load_env_before_app_and_respect_external_settings(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AUTH_JWT_SECRET", raising=False)
    monkeypatch.setenv("SPLITLAB_ENV", "production")
    (tmp_path / ".env").write_text("SPLITLAB_ENV=development\nAUTH_JWT_SECRET=" + "a" * 48)
    configure(True)
    assert os.environ["AUTH_JWT_SECRET"] == "a" * 48
    assert os.environ["SPLITLAB_ENV"] == "production"
