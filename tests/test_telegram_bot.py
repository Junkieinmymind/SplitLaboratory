import asyncio
from unittest.mock import AsyncMock

import pytest

from splitlab.telegram_bot import build_dispatcher, create_bot, webapp_url


@pytest.mark.parametrize("value", [
    "http://example.org", "https://127.0.0.1", "https://localhost",
    "https://example.org/?secret=1", "https://user@example.org", "https://example.org/app",
])
def test_invalid_origin(value):
    with pytest.raises(ValueError):
        webapp_url(value)


def test_missing_settings_without_network(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    with pytest.raises(SystemExit, match="TELEGRAM_BOT_TOKEN"):
        create_bot()
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "fake")
    monkeypatch.setenv("TELEGRAM_WEBAPP_URL", "")
    with pytest.raises(SystemExit, match="TELEGRAM_WEBAPP_URL"):
        create_bot(require_webapp=True)


@pytest.mark.parametrize("command,chat,configured,button", [
    ("/start", "private", True, True),
    ("/app", "private", True, True),
    ("/help", "private", True, True),
    ("/unknown", "private", True, True),
    ("/start", "group", True, False),
    ("/start", "private", False, False),
    ("/demo", "private", True, False),
])
def test_commands(monkeypatch, command, chat, configured, button):
    aiogram = pytest.importorskip("aiogram")
    from aiogram.types import Message, Update

    answer = AsyncMock()
    monkeypatch.setattr(Message, "answer", answer)

    async def dispatch():
        origin = webapp_url("https://demo.example.org/") if configured else None
        dispatcher = build_dispatcher(origin)
        update = Update.model_validate({"update_id": 1, "message": {
            "message_id": 2, "date": 1700000000, "text": command,
            "chat": {"id": 3, "type": chat},
        }})
        async with aiogram.Bot("123456:offline_fixture") as bot:
            await dispatcher.feed_update(bot, update)

    asyncio.run(dispatch())
    answer.assert_awaited_once()
    text = answer.await_args.args[0]
    assert ("итоговый лимит" if command == "/demo" else "/demo") in text
    markup = answer.await_args.kwargs.get("reply_markup")
    if button:
        assert markup.inline_keyboard[0][0].web_app.url == "https://demo.example.org/?source=telegram"
    else:
        assert markup is None


def test_combined_start_and_shutdown(tmp_path, monkeypatch):
    aiogram = pytest.importorskip("aiogram")
    import sys

    import uvicorn
    from fastapi.testclient import TestClient

    from splitlab import api
    from splitlab.__main__ import main

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AUTH_JWT_SECRET", "x" * 48)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:offline_fixture")
    monkeypatch.setenv("TELEGRAM_WEBAPP_URL", "https://demo.example.org")
    monkeypatch.setattr(sys, "argv", ["splitlab", "--telegram"])
    monkeypatch.setattr(api, "app", api.create_app(tmp_path / "test.sqlite3", auth_secret_key="x" * 48))
    from types import SimpleNamespace
    monkeypatch.setattr(aiogram.Bot, "get_webhook_info", AsyncMock(return_value=SimpleNamespace(url="")))
    monkeypatch.setattr(aiogram.Bot, "get_me", AsyncMock())
    events = []

    async def polling(*args, **kwargs):
        events.append("started")
        try:
            await asyncio.Event().wait()
        finally:
            events.append("stopped")

    def serve(app, host, port):
        assert host == "127.0.0.1"
        with TestClient(app) as client:
            assert client.get("/api/health").status_code == 200
            assert client.get("/?source=telegram").status_code == 200

    monkeypatch.setattr(aiogram.Dispatcher, "start_polling", polling)
    monkeypatch.setattr(uvicorn, "run", serve)
    main()
    assert events == ["started", "stopped"]
