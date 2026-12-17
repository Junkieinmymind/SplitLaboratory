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


@pytest.mark.parametrize("offline", [False, True])
def test_combined_start_and_shutdown(tmp_path, monkeypatch, offline):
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
    check = AsyncMock(side_effect=TimeoutError if offline else None)
    monkeypatch.setattr(aiogram.Bot, "get_me", check)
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
    check.assert_awaited_once()
    assert events == ([] if offline else ["started", "stopped"])


def test_network_backoff_and_single_recovery(caplog):
    pytest.importorskip("aiogram")
    from types import SimpleNamespace
    from unittest.mock import call

    from aiogram.exceptions import TelegramRetryAfter
    from aiogram.methods import GetMe

    from splitlab.telegram_runtime import run_bot

    async def scenario():
        sleep = AsyncMock()
        bot = AsyncMock()
        bot.get_webhook_info.return_value = SimpleNamespace(url="")
        bot.get_me.side_effect = [
            OSError("private-marker"), TimeoutError(), TimeoutError(), TimeoutError(),
            TimeoutError(), TimeoutError(),
            TelegramRetryAfter(method=GetMe(), message="private-marker", retry_after=95),
            True,
        ]
        events = []

        async def notifications(bot):
            events.append("on")
            try:
                await asyncio.Event().wait()
            finally:
                events.append("off")

        async def poll(bot, **kwargs):
            assert kwargs == {"handle_signals": False, "close_bot_session": False}
            await asyncio.sleep(0)

        dispatcher = AsyncMock()
        dispatcher.start_polling.side_effect = poll
        await run_bot(bot, dispatcher, SimpleNamespace(run=notifications), sleep=sleep)
        assert sleep.await_args_list == [call(n) for n in (5, 10, 20, 40, 60, 60, 95)]
        dispatcher.start_polling.assert_awaited_once()
        assert events == ["on", "off"]

    asyncio.run(scenario())
    assert "private-marker" not in caplog.text


@pytest.mark.parametrize("webhook", [True, False])
def test_permanent_telegram_error_stops_only_bot(webhook, caplog):
    pytest.importorskip("aiogram")
    from types import SimpleNamespace

    from aiogram.exceptions import TelegramUnauthorizedError
    from aiogram.methods import GetMe

    from splitlab.telegram_runtime import run_bot

    bot, dispatcher, subscriptions, sleep = (AsyncMock() for _ in range(4))
    bot.get_webhook_info.return_value = SimpleNamespace(url="private-marker" if webhook else "")
    bot.get_me.side_effect = TelegramUnauthorizedError(method=GetMe(), message="private-marker")
    asyncio.run(run_bot(bot, dispatcher, subscriptions, sleep=sleep))
    assert bot.get_me.await_count == int(not webhook)
    bot.delete_webhook.assert_not_awaited()
    dispatcher.start_polling.assert_not_awaited()
    subscriptions.run.assert_not_awaited()
    sleep.assert_not_awaited()
    assert "private-marker" not in caplog.text


def test_tour_navigation_and_private_launch(monkeypatch):
    aiogram = pytest.importorskip("aiogram")
    from aiogram.types import CallbackQuery, Message, Update

    from splitlab.showcase import walkthrough

    origin = webapp_url("https://demo.example.org")
    answer, edit, ack = AsyncMock(), AsyncMock(), AsyncMock()
    monkeypatch.setattr(Message, "answer", answer)
    monkeypatch.setattr(Message, "edit_text", edit)
    monkeypatch.setattr(CallbackQuery, "answer", ack)

    async def dispatch():
        dispatcher = build_dispatcher(origin)
        person = {"id": 123, "first_name": "Demo", "is_bot": False}
        message = {"message_id": 1, "date": 1700000000, "from": person,
                   "chat": {"id": 123, "type": "private"}, "text": "/start"}
        async with aiogram.Bot("123456:offline_fixture") as bot:
            async def send(payload):
                await dispatcher.feed_update(bot, Update.model_validate({"update_id": 1, **payload}))

            await send({"message": message})
            keyboard = answer.await_args.kwargs["reply_markup"].inline_keyboard
            assert keyboard[1][0].callback_data == "tour:0"
            query = {"id": "test", "from": person, "chat_instance": "abc", "message": message}
            for step in (0, 1, 0, 6, 0):
                await send({"callback_query": {**query, "data": f"tour:{step}"}})
                assert walkthrough()[step] in edit.await_args.args[0]
                rows = edit.await_args.kwargs["reply_markup"].inline_keyboard
                assert rows[-1][0].web_app.url == origin
                assert rows[0][-1].callback_data == f"tour:{(step + 1) % 7}"
            await send({"message": {**message, "text": "/progress"}})
            assert "1/7" in answer.await_args.args[0]
            await send({"callback_query": {**query, "data": "tour:99"}})
            group = {**message, "chat": {"id": -4, "type": "group"}}
            await send({"callback_query": {**query, "data": "tour:1", "message": group}})
            assert edit.await_count == 5
            assert ack.await_count == 7

    asyncio.run(dispatch())


def test_private_catalogue_and_training(monkeypatch):
    aiogram = pytest.importorskip("aiogram")
    from aiogram.types import CallbackQuery, Message, Update

    from splitlab.telegram_shop import Item, card

    origin = webapp_url("https://demo.example.org")
    answer, edit, ack = AsyncMock(), AsyncMock(), AsyncMock()
    monkeypatch.setattr(Message, "answer", answer)
    monkeypatch.setattr(Message, "edit_text", edit)
    monkeypatch.setattr(CallbackQuery, "answer", ack)

    async def dispatch():
        dispatcher = build_dispatcher(origin)
        person = {"id": 123, "first_name": "Demo", "is_bot": False}
        message = {"message_id": 1, "date": 1700000000, "from": person,
                   "chat": {"id": 123, "type": "private"}, "text": "/catalog"}
        query = {"id": "test", "from": person, "chat_instance": "abc", "message": message}
        async with aiogram.Bot("123456:offline_fixture") as bot:
            async def send(payload):
                await dispatcher.feed_update(bot, Update.model_validate({"update_id": 1, **payload}))

            await send({"message": message})
            rows = answer.await_args.kwargs["reply_markup"].inline_keyboard
            assert rows[-1][0].web_app.url == origin + "&product=headphones"
            data = rows[1][0].callback_data
            for paid in range(5):
                await send({"callback_query": {**query, "data": data}})
                assert f"Внесено {paid} из 4" in edit.await_args.args[0]
                data = edit.await_args.kwargs["reply_markup"].inline_keyboard[0][0].callback_data
            assert "Осталось внести 0 ₽" in edit.await_args.args[0]
            await send({"callback_query": {**query, "data": "trial:0:1:0000000000000000"}})
            assert "Каталог изменился" in answer.await_args.args[0]
            await send({"callback_query": {**query, "data": "shop:1"}})
            assert "клавиатура" in edit.await_args.args[0]
            await send({"message": {**message, "text": "/payments"}})
            button = answer.await_args.kwargs["reply_markup"].inline_keyboard[0][0]
            assert button.web_app.url == origin + "&section=payments"
            group = {**message, "chat": {"id": -4, "type": "group"}}
            await send({"message": group})
            await send({"callback_query": {**query, "data": "shop:1", "message": group}})
            assert edit.await_count == 6 and answer.await_count == 3
            assert ack.await_count == 8

    asyncio.run(dispatch())
    text, keyboard = card(Item("demo", "Монитор", 1_800_000), 0, 1, origin, 0)
    assert "выше лимита" in text
    assert not any(b.callback_data and b.callback_data.startswith("trial:")
                   for row in keyboard.inline_keyboard for b in row)
    text, keyboard = card(Item("A & B", "Товар", 101), 0, 1, origin)
    assert "0,25 ₽ + 0,25 ₽ + 0,25 ₽ + 0,26 ₽" in text
    assert keyboard.inline_keyboard[-1][0].web_app.url.endswith("&product=A+%26+B")


def test_private_explanation_rechecks_item_and_preserves_steps(monkeypatch):
    aiogram = pytest.importorskip("aiogram")
    from aiogram.types import CallbackQuery, Message, Update

    from splitlab import telegram_shop as shop

    item = shop.Item("demo", "private-product-marker", 800000)
    monkeypatch.setattr(shop, "get_item", AsyncMock(return_value=(item, 1)))
    explain = AsyncMock(return_value=("Учебное пояснение.", "gigachat"))
    monkeypatch.setattr(shop, "explain_async", explain)
    answer, edit, ack = AsyncMock(), AsyncMock(), AsyncMock()
    monkeypatch.setattr(Message, "answer", answer)
    monkeypatch.setattr(Message, "edit_text", edit)
    monkeypatch.setattr(CallbackQuery, "answer", ack)

    async def dispatch():
        dispatcher = build_dispatcher()
        _, markup = shop.card(item, 0, 1, None, 2)
        why = next(b.callback_data for row in markup.inline_keyboard for b in row
                   if b.callback_data.startswith("why:"))
        person = {"id": 123, "first_name": "private-user-marker", "is_bot": False}
        async with aiogram.Bot("123456:offline_fixture") as bot:
            for index, (chat, data) in enumerate([
                ("group", why), ("private", "why:0:0000000000000000"), ("private", why)
            ]):
                update = Update.model_validate({"update_id": index, "callback_query": {
                    "id": "test", "from": person, "chat_instance": "abc", "data": data,
                    "message": {"message_id": 1, "date": 1700000000,
                                "chat": {"id": 123, "type": chat}, "text": "test"},
                }})
                await dispatcher.feed_update(bot, update)

    asyncio.run(dispatch())
    explain.assert_awaited_once()
    assert "private-" not in str(explain.await_args)
    assert explain.await_args.args[0]["approved"] is True
    assert "GigaChat" in answer.await_args.args[0]
    assert answer.await_count == 2 and ack.await_count == 3
    edit.assert_not_awaited()


def test_get_updates_honours_flood_control(monkeypatch):
    pytest.importorskip("aiogram")
    from aiogram.exceptions import TelegramRetryAfter
    from aiogram.methods import GetMe, GetUpdates

    from splitlab.telegram_bot import respect_polling_limit

    sleep = AsyncMock()
    monkeypatch.setattr(asyncio, "sleep", sleep)

    async def scenario():
        for method in (GetMe(), GetUpdates()):
            request = AsyncMock(side_effect=TelegramRetryAfter(method=method, message="test", retry_after=5))
            with pytest.raises(TelegramRetryAfter):
                await respect_polling_limit(request, object(), method)
            request.assert_awaited_once()
        sleep.assert_awaited_once_with(5)

    asyncio.run(scenario())


def test_polling_transitions_per_session(capsys):
    pytest.importorskip("aiogram")
    from aiogram.methods import GetMe, GetUpdates

    from splitlab.telegram_bot import polling_monitor

    async def scenario():
        monitor = polling_monitor()
        poll = GetUpdates()
        request = AsyncMock(return_value=[])
        await monitor(request, None, GetMe())
        assert not capsys.readouterr().out
        for _ in range(50):
            assert await monitor(request, None, poll) == []
        assert capsys.readouterr().out.splitlines() == ["Telegram getUpdates ready"]

        request.side_effect = TimeoutError("private-marker")
        for _ in range(10):
            with pytest.raises(TimeoutError):
                await monitor(request, None, poll)
        assert capsys.readouterr().out.splitlines() == ["Telegram getUpdates failed (TimeoutError)"]

        request.side_effect = None
        request.return_value = ["private-marker"]
        assert await monitor(request, None, poll) is request.return_value
        await polling_monitor()(request, None, poll)
        assert capsys.readouterr().out.splitlines() == [
            "Telegram getUpdates recovered", "Telegram getUpdates ready",
        ]
        request.side_effect = asyncio.CancelledError()
        with pytest.raises(asyncio.CancelledError):
            await monitor(request, None, poll)
        assert not capsys.readouterr().out

    asyncio.run(scenario())


def test_railway_app_button_from_public_domain(monkeypatch, tmp_path):
    pytest.importorskip("aiogram")
    from pathlib import Path
    from runpy import run_path

    from aiogram.types import Message, Update

    configure = run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "railway_start.py"))["configure"]
    monkeypatch.chdir(tmp_path)
    env = {
        "RAILWAY_VOLUME_MOUNT_PATH": "/data",
        "RAILWAY_PUBLIC_DOMAIN": "example.up.railway.app",
        "TELEGRAM_BOT_TOKEN": "123456:offline_fixture",
    }
    assert "--telegram" in configure(env)
    for name in ("TELEGRAM_WEBAPP_URL", "TELEGRAM_BOT_TOKEN"):
        monkeypatch.setenv(name, env[name])
    answer = AsyncMock()
    monkeypatch.setattr(Message, "answer", answer)

    async def scenario():
        bot, dispatcher = create_bot(require_webapp=True)
        async with bot:
            update = Update.model_validate({"update_id": 1, "message": {
                "message_id": 2, "date": 1700000000, "text": "/app",
                "chat": {"id": 3, "type": "private"},
            }})
            await dispatcher.feed_update(bot, update)

    asyncio.run(scenario())
    answer.assert_awaited_once()
    button = answer.await_args.kwargs["reply_markup"].inline_keyboard[0][0]
    assert button.web_app.url == "https://example.up.railway.app/?source=telegram"
