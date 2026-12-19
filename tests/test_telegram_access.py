import asyncio
import hashlib
import hmac
import json
import time
from dataclasses import replace
from unittest.mock import AsyncMock
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from splitlab import api
from splitlab.telegram_delivery import Subscriptions

TOKEN = "123456:offline_fixture"


def signed(nonce, age=0):
    fields = {
        "query_id": nonce, "auth_date": str(int(time.time()) - age),
        "user": json.dumps({"id": 123, "first_name": "Demo", "is_bot": False}),
    }
    text = "\n".join(f"{key}={value}" for key, value in sorted(fields.items()))
    key = hmac.digest(b"WebAppData", TOKEN.encode(), hashlib.sha256)
    fields["hash"] = hmac.digest(key, text.encode(), hashlib.sha256).hex()
    return {"init_data": urlencode(fields)}


def test_paired_telegram_login_and_session_notifications(tmp_path, monkeypatch):
    pytest.importorskip("aiogram")
    monkeypatch.setattr(api, "settings", replace(api.settings, telegram_bot_token=TOKEN))
    with TestClient(api.create_app(tmp_path / "pair.sqlite3", auth_secret_key="a"*48)) as c:
        pair = "/api/v1/users/me/telegram"
        login = "/api/v1/auth/telegram"
        body = {"username": "demo_owner", "password": "synthetic password"}
        assert c.post("/api/v1/auth/register", json=body).status_code == 201
        token = c.post("/api/v1/auth/login", json=body).json()["access_token"]
        h = {"Authorization": f"Bearer {token}"}
        assert c.get(pair).status_code == 401
        assert c.get(pair, headers=h).json() == {"linked": False}
        launch = signed("a")
        assert c.post(pair, json=launch).status_code == 401
        assert c.post(pair, headers=h, json=signed("expired", 600)).status_code == 400
        assert c.post(pair, headers=h, json={"init_data": "bad"}).status_code == 400
        assert c.post(login, json=launch).status_code == 400
        assert c.post(pair, headers=h, json=launch).status_code == 200
        assert c.get(pair, headers=h).json() == {"linked": True}
        assert c.post(login, json=launch).status_code == 409
        jwt = c.post(login, json=signed("b")).json()["access_token"]
        assert c.get("/api/v1/auth/me", headers={"Authorization": "Bearer " + jwt}).json()["username"] == "demo_owner"
        from datetime import UTC, datetime

        from splitlab.telegram_bot import linked_summary

        @c.app.get("/test-summary/{chat_id}")
        async def summary(chat_id: int):
            return await linked_summary(TOKEN, chat_id)

        assert c.get("/test-summary/123").json()["total"] == 0
        result = c.post("/api/v1/underwriting/applications", headers=h, json={
            "product_id": "headphones", "first_due_date": datetime.now(UTC).date().isoformat(),
            "profile": {"income": "90000.00", "monthly_expenses": "35000.00", "existing_obligations": "0.00"},
        })
        assert result.status_code == 201
        stats = c.get("/test-summary/123").json()
        assert stats["total"] == 4 and stats["outstanding"] == "8000.00"
        assert stats == c.get("/api/v1/users/me/summary", headers=h).json()
        assert c.get("/test-summary/999").json() is None
        bot = AsyncMock()
        bot.token = TOKEN
        subscribers = Subscriptions()
        subscribers.webapp_url = "https://demo.example.org/?source=telegram"
        from splitlab.telegram_bot import linked_snapshot
        from splitlab.telegram_delivery import pending_preview

        @c.app.get("/test-preview")
        async def preview():
            link, (rows, shortage) = await linked_snapshot(TOKEN, 123, pending_preview)
            return {"enabled": subscribers.is_subscribed(123, link), "rows": rows, "shortage": shortage}

        before = c.get("/test-preview").json()
        assert before["shortage"] == 200000
        assert not before["enabled"] and len(before["rows"]) == 1
        assert before["rows"][0][1:] == [200000, "upcoming"]
        assert not subscribers.chats
        # Run in the application's async context through a test-only route.
        @c.app.get("/test-delivery")
        async def deliver():
            assert not await subscribers.subscribe(bot, 999)
            assert await subscribers.subscribe(bot, 123)
            await subscribers.tick(bot)
            await subscribers.tick(bot)
            return True

        assert c.get("/test-delivery").json()
        bot.send_message.assert_awaited_once()
        assert bot.send_message.await_args.kwargs["protect_content"]
        assert c.get("/test-preview").json() == {**before, "enabled": True}
        part = result.json()["order"]["payment_plan"]["installments"][0]["installment_id"]
        assert c.post("/api/v1/wallets/me/topup", headers=h,
                      json={"amount": "2000.00", "idempotency_key": "preview"}).status_code == 201
        assert c.get("/test-preview").json()["shortage"] == 0
        assert c.post(f"/api/v1/installments/{part}/pay", headers=h | {"Idempotency-Key": part}).status_code == 200
        assert c.get("/test-preview").json() == {"enabled": True, "rows": [], "shortage": None}
        keyboard = bot.send_message.await_args.kwargs["reply_markup"]
        assert keyboard.inline_keyboard[0][0].web_app.url == subscribers.webapp_url + "&section=payments"
        assert c.delete(pair, headers=h).status_code == 200
        assert c.get(pair, headers=h).json() == {"linked": False}

        assert c.get("/test-summary/123").json() is None

        @c.app.get("/test-detach")
        async def detach():
            await subscribers.tick(bot)
            return len(subscribers.chats)

        assert c.get("/test-detach").json() == 0
        bot.send_message.assert_awaited_once()
        assert c.post(login, json=signed("c")).status_code == 400


def test_private_tour_and_project():
    aiogram = pytest.importorskip("aiogram")
    from aiogram.types import Message, Update

    from splitlab.telegram_bot import build_dispatcher

    async def dispatch(answer):
        dispatcher = build_dispatcher()
        async with aiogram.Bot(TOKEN) as bot:
            for index, command in enumerate(["tour", "next", "progress", "reset", "project", "stop"]):
                update = Update.model_validate({"update_id": index, "message": {
                    "message_id": index + 1, "date": 1700000000, "text": "/" + command,
                    "chat": {"id": 123, "type": "private"},
                    "from": {"id": 123, "is_bot": False, "first_name": "Demo"},
                }})
                await dispatcher.feed_update(bot, update)
        replies = [call.args[0] for call in answer.await_args_list]
        assert all(f"{n}/7" in replies[i] for i, n in enumerate([1, 2, 2, 1]))
        assert "main/docs/PROJECT_BOARD.md" in replies[4]
        assert "/actions" in replies[4] and "запуск" in replies[5]

    with pytest.MonkeyPatch.context() as patch:
        answer = AsyncMock()
        patch.setattr(Message, "answer", answer)
        asyncio.run(dispatch(answer))


def test_subscription_revoked_during_delivery(monkeypatch):
    from types import SimpleNamespace
    from unittest.mock import Mock

    import splitlab.telegram_delivery as delivery

    async def scenario(stop):
        bot = AsyncMock()
        bot.token = TOKEN
        subscriptions = delivery.Subscriptions()
        subscriptions.chats[123] = ("owner", "created", set())
        links = Mock()
        links.filter.return_value.exists = AsyncMock(side_effect=[True, stop])
        monkeypatch.setattr(delivery, "TelegramLink", links)
        monkeypatch.setattr(delivery, "refresh_schedule", AsyncMock())
        alerts = Mock()
        alert = SimpleNamespace(reminder_id="a", message_text="demo")

        async def pending():
            if stop:
                subscriptions.chats.pop(123)
            return True

        alerts.filter.side_effect = [
            AsyncMock(return_value=[alert])(), SimpleNamespace(exists=pending)
        ]
        monkeypatch.setattr(delivery, "Reminder", alerts)
        await subscriptions.tick(bot)
        bot.send_message.assert_not_awaited()
        assert not subscriptions.chats
        assert links.filter.call_count == 2

    asyncio.run(scenario(True))
    asyncio.run(scenario(False))


def test_telegram_shop_reads_active_database_products(tmp_path):
    pytest.importorskip("aiogram")
    from splitlab.models import Product
    from splitlab.telegram_shop import get_item

    app = api.create_app(tmp_path / "store.sqlite3", auth_secret_key="a" * 48)

    @app.get("/test-catalogue")
    async def catalogue():
        await Product.all().update(is_active=False)
        assert await get_item(0, True) == (None, 0)
        await Product.filter(product_id="headphones").update(is_active=True, price_minor=810001)
        item, count = await get_item(0, True)
        assert count == 1 and item.price == 810001 and item.key == "headphones"
        assert await get_item(1, True) == (None, 1)
        return True

    with TestClient(app) as client:
        assert client.get("/test-catalogue").json()


def test_summary_private_dispatch(monkeypatch):
    from datetime import date

    aiogram = pytest.importorskip("aiogram")
    from aiogram.types import Message, Update

    from splitlab import telegram_bot

    stats = dict(total=4, paid=2, paid_amount="4000.00", outstanding="4000.00",
                 paid_on_time=1, on_time_percent=50, overdue=1,
                 next_due=date(2032, 2, 29), next_total="2000.00")
    answer = AsyncMock()
    lookup = AsyncMock(side_effect=[stats, None, RuntimeError("internal detail")])
    monkeypatch.setattr(Message, "answer", answer)
    monkeypatch.setattr(telegram_bot, "linked_summary", lookup)
    url = "https://demo.example.org/?source=telegram"
    subscriptions = Subscriptions()

    async def dispatch():
        dispatcher = telegram_bot.build_dispatcher(url, subscriptions)
        async with aiogram.Bot(TOKEN) as bot:
            for i, (kind, sender) in enumerate([
                ("group", 123), ("private", 456), ("private", 123), ("private", 123), ("private", 123),
            ]):
                update = Update.model_validate({"update_id": i, "message": {
                    "message_id": i + 1, "date": 1700000000, "text": "/summary 999",
                    "chat": {"id": 123, "type": kind},
                    "from": {"id": sender, "is_bot": False, "first_name": "Demo"},
                }})
                await dispatcher.feed_update(bot, update)

    asyncio.run(dispatch())
    assert not subscriptions.chats
    assert lookup.await_count == 3 and all(c.args == (TOKEN, 123) for c in lookup.await_args_list)
    personal, unlinked, failed = answer.await_args_list
    assert personal.kwargs["protect_content"]
    assert personal.kwargs["reply_markup"].inline_keyboard[0][0].web_app.url == url + "&section=payments"
    assert all(t in personal.args[0] for t in ("2 из 4", "50%", "Старейший долг", "29.02.2032", "2000.00"))
    assert "Привязать Telegram" in unlinked.args[0] and "4000" not in unlinked.args[0]
    assert "Попробуй" in failed.args[0] and "internal detail" not in failed.args[0]


def test_summary_revoked_while_reading(monkeypatch):
    from unittest.mock import Mock

    from splitlab import models, payment_summary, telegram_bot, timeline

    links = Mock()
    links.filter.return_value.first = AsyncMock(return_value=Mock(user_id="owner", created_at="stamp"))
    links.filter.return_value.exists = AsyncMock(return_value=False)
    monkeypatch.setattr(models, "TelegramLink", links)
    monkeypatch.setattr(timeline, "refresh_schedule", AsyncMock())
    monkeypatch.setattr(payment_summary, "payment_totals", AsyncMock(return_value={"total": 4}))
    assert asyncio.run(telegram_bot.linked_summary(TOKEN, 123)) is None
    assert links.filter.call_args.kwargs["created_at"] == "stamp"
    assert links.filter.call_args.kwargs["user_id"] == "owner"


def test_summary_empty_upcoming_and_finished():
    from datetime import date

    from splitlab.telegram_bot import summary_text

    assert "Пока нет" in summary_text({"total": 0})
    stats = dict(total=1, paid=0, paid_amount="0.00", outstanding="100.00", overdue=0,
                 next_due=date(2030, 4, 1), next_total="100.00")
    upcoming = summary_text(stats)
    assert "01.04.2030" in upcoming and "%" not in upcoming
    stats.update(paid=1, paid_amount="100.00", paid_on_time=1, on_time_percent=100, outstanding="0.00", next_due=None)
    finished = summary_text(stats)
    assert "100%" in finished and "Все взносы оплачены" in finished and "01.04.2030" not in finished


def test_reminders_private_status_and_stop(monkeypatch):
    from datetime import date
    from types import SimpleNamespace

    aiogram = pytest.importorskip("aiogram")
    from aiogram.types import Message, Update

    from splitlab import telegram_bot

    link = SimpleNamespace(user_id="owner", created_at="new")
    rows = [(date(2032, 3, 1), 12345, "overdue")] + [(date(2032, 3, 2), 500, "upcoming")] * 5
    lookup = AsyncMock(side_effect=[(link, (rows, None)), (link, ([], None)), None, RuntimeError("internal detail")])
    answer = AsyncMock()
    monkeypatch.setattr(telegram_bot, "linked_snapshot", lookup)
    monkeypatch.setattr(Message, "answer", answer)
    subscriptions = Subscriptions()
    subscriptions.chats[123] = ("owner", "old", set())
    assert not subscriptions.is_subscribed(123, link)
    subscriptions.chats[123] = ("owner", "new", set())
    url = "https://demo.example.org/?source=telegram"

    async def dispatch():
        dispatcher = telegram_bot.build_dispatcher(url, subscriptions)
        async with aiogram.Bot(TOKEN) as bot:
            for i, (kind, sender, cmd) in enumerate([
                ("group", 123, "reminders"), ("private", 456, "reminders"), ("private", 456, "stop"),
                ("private", 123, "reminders 999"), ("private", 123, "stop"), ("private", 123, "reminders"),
                ("private", 123, "reminders"), ("private", 123, "reminders"),
            ]):
                update = Update.model_validate({"update_id": i, "message": {
                    "message_id": i + 1, "date": 1700000000, "text": "/" + cmd,
                    "chat": {"id": 123, "type": kind},
                    "from": {"id": sender, "is_bot": False, "first_name": "Demo"},
                }})
                await dispatcher.feed_update(bot, update)

    asyncio.run(dispatch())
    assert not subscriptions.chats
    assert lookup.await_count == 4 and all(c.args[:2] == (TOKEN, 123) for c in lookup.await_args_list)
    active, stopped, empty, missing, failed = answer.await_args_list
    assert active.kwargs["protect_content"]
    assert active.kwargs["reply_markup"].inline_keyboard[0][0].web_app.url == url + "&section=payments"
    assert "Просрочено · 01.03.2032 · 123.45 ₽" in active.args[0]
    assert active.args[0].count("₽") == 5 and "первые 5" in active.args[0] and "/stop" in active.args[0]
    assert "отключены" in stopped.args[0]
    assert "напоминаний нет" in empty.args[0] and "/notify" in empty.args[0]
    assert "Привязать Telegram" in missing.args[0] and "/reminders" in missing.args[0]
    assert "internal detail" not in failed.args[0] and "/reminders" in failed.args[0]


def test_reminder_coverage_is_limited_to_complete_lists():
    from datetime import date

    from splitlab.telegram_bot import reminder_text

    rows = [(date(2032, 1, 1), 100, "upcoming")]
    assert "не хватает 0.01 ₽" in reminder_text(rows, False, 1)
    assert "Оплата вручную" in reminder_text(rows, True, 0)
    assert "кошельке" not in reminder_text(rows * 6, True, 0)
    assert "кошельке" not in reminder_text([], False, None)


def test_advice_tracks_profile_payments_and_overdue(tmp_path, monkeypatch):
    from datetime import UTC, datetime, timedelta

    pytest.importorskip("aiogram")
    from splitlab import timeline
    from splitlab.telegram_advice import next_step
    from splitlab.telegram_bot import linked_snapshot

    now = datetime(2032, 2, 29, 12, tzinfo=UTC)

    async def fixed_time(user_id, connection=None):
        return now

    monkeypatch.setattr(timeline, "business_now", fixed_time)
    monkeypatch.setattr(api, "settings", replace(api.settings, telegram_bot_token=TOKEN))
    with TestClient(api.create_app(tmp_path / "advice.sqlite3", auth_secret_key="a"*48)) as c:
        account = {"username": "demo_advice", "password": "synthetic password"}
        assert c.post("/api/v1/auth/register", json=account).status_code == 201
        token = c.post("/api/v1/auth/login", json=account).json()["access_token"]
        h = {"Authorization": f"Bearer {token}"}
        pair = "/api/v1/users/me/telegram"
        assert c.post(pair, headers=h, json=signed("advice")).status_code == 200

        @c.app.get("/test-advice/{chat_id}")
        async def advice(chat_id: int):
            snapshot = await linked_snapshot(TOKEN, chat_id, next_step)
            return snapshot[1] if snapshot else None

        def read():
            return c.get("/test-advice/123").json()

        assert "без сохранения" in read()[0]
        assert c.get("/test-advice/456").json() is None
        path = "/api/v1/underwriting/applications"
        profile = {"income": "90000.00", "monthly_expenses": "35000.00", "existing_obligations": "10000.00"}
        body = {"profile": profile, "product_id": "monitor", "profile_storage_consent": True}
        for income, expected in [
            ("46000.00", "ниже минимума"),
            ("55000.00", "нет товаров"),
            ("64000.00", "4200.00"),
        ]:
            candidate = body | {"profile": profile | {"income": income}}
            assert c.post(path, headers=h, json=candidate).status_code == 201
            text, payments = read()
            assert not payments and expected in text and "5500.00" not in text
        assert "1050.00" in text
        assert c.post(path, headers=h, json=body).status_code == 201
        text, payments = read()
        assert not payments and "10100.00" in text and "90000" not in text
        assert text.index("4200.00") < text.index("5500.00") and "1050.00" in text
        assert "18000" not in text and "8000" not in text
        assert c.get("/api/v1/users/me/summary", headers=h).json()["total"] == 0
        order = {"product_id": "headphones", "first_due_date": now.date().isoformat()}
        assert c.post(path, headers=h, json=order).status_code == 201
        text, payments = read()
        assert payments and "29.02.2032" in text and "Не хватает 2000.00" in text
        assert c.post("/api/v1/wallets/me/topup", headers=h,
                      json={"amount": "2000.00", "idempotency_key": "advice"}).status_code == 201
        assert "средств хватает" in read()[0]
        now += timedelta(days=1)
        text, payments = read()
        assert payments and "просрочка" in text and "Варианты" not in text
        assert c.delete(pair, headers=h).status_code == 200
        assert read() is None


def test_private_advice_command(monkeypatch):
    aiogram = pytest.importorskip("aiogram")
    from aiogram.types import Message, Update

    from splitlab import telegram_bot

    answer = AsyncMock()
    lookup = AsyncMock(side_effect=[None, (object(), ("Проверь график", True)), (object(), ("Каталог", False))])
    monkeypatch.setattr(telegram_bot, "linked_snapshot", lookup)
    monkeypatch.setattr(Message, "answer", answer)
    url = "https://demo.example.org/?source=telegram"
    subscriptions = Subscriptions()

    async def dispatch():
        dispatcher = telegram_bot.build_dispatcher(url, subscriptions)
        async with aiogram.Bot(TOKEN) as bot:
            for i, kind in enumerate(["group", "private", "private", "private"]):
                update = Update.model_validate({"update_id": i, "message": {
                    "message_id": i + 1, "date": 1700000000, "text": "/advice 999",
                    "chat": {"id": 123, "type": kind},
                    "from": {"id": 123, "is_bot": False, "first_name": "Demo"},
                }})
                await dispatcher.feed_update(bot, update)

    asyncio.run(dispatch())
    missing, payments, catalog = answer.await_args_list
    assert "Привязать Telegram" in missing.args[0] and "/advice" in missing.args[0]
    assert lookup.await_count == 3 and all(c.args[:2] == (TOKEN, 123) for c in lookup.await_args_list)
    assert payments.kwargs["protect_content"] and catalog.kwargs["protect_content"]
    assert payments.kwargs["reply_markup"].inline_keyboard[0][0].web_app.url == url + "&section=payments"
    assert catalog.kwargs["reply_markup"].inline_keyboard[0][0].web_app.url == url
    assert not subscriptions.chats


@pytest.mark.parametrize("failure", ["blocked", "replaced", "limited", "stopped"])
def test_delivery_rechecks_after_transport_errors(monkeypatch, caplog, failure):
    pytest.importorskip("aiogram")
    from types import SimpleNamespace
    from unittest.mock import Mock

    from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
    from aiogram.methods import SendMessage

    import splitlab.telegram_delivery as delivery

    async def scenario():
        clock = Mock(return_value=100)
        monkeypatch.setattr(delivery, "monotonic", clock)
        links = Mock()
        links.filter.return_value.exists = AsyncMock(return_value=True)
        monkeypatch.setattr(delivery, "TelegramLink", links)
        monkeypatch.setattr(delivery, "refresh_schedule", AsyncMock())
        alert = SimpleNamespace(reminder_id="a", message_text="demo")

        def reminders(**filters):
            if "reminder_id" in filters:
                return SimpleNamespace(exists=AsyncMock(return_value=True))
            return AsyncMock(return_value=[alert])()

        monkeypatch.setattr(delivery.Reminder, "filter", reminders)
        subscriptions = Subscriptions()
        subscriptions.chats = {123: ("one", "old", set()), 456: ("two", "old", set())}
        bot = AsyncMock()
        bot.token = TOKEN
        method = SendMessage(chat_id=123, text="demo")

        async def send(chat_id, text, **options):
            if chat_id != 123:
                return
            if failure == "replaced":
                subscriptions.chats[123] = ("new", "new", set())
            if failure in ("blocked", "replaced"):
                raise TelegramForbiddenError(method=method, message="private-marker")
            raise TelegramRetryAfter(method=method, message="private-marker", retry_after=125)

        bot.send_message.side_effect = send
        await subscriptions.tick(bot)
        if failure in ("blocked", "replaced"):
            assert subscriptions.chats[456][2] == {"a"}
            if failure == "blocked":
                assert 123 not in subscriptions.chats
            else:
                assert subscriptions.chats[123] == ("new", "new", set())
            return

        assert not subscriptions.chats[123][2]
        if failure == "stopped":
            subscriptions.chats.pop(123)
        bot.send_message.side_effect = None
        clock.return_value = 224.99
        await subscriptions.tick(bot)
        bot.send_message.assert_awaited_once()
        clock.return_value = 225
        await subscriptions.tick(bot)
        await subscriptions.tick(bot)
        expected = [123, 456] if failure == "stopped" else [123, 123, 456]
        assert [c.args[0] for c in bot.send_message.await_args_list] == expected

    asyncio.run(scenario())
    assert "private-marker" not in caplog.text


def test_notify_recovers_after_lookup_error(monkeypatch):
    aiogram = pytest.importorskip("aiogram")
    from aiogram.types import Message, Update

    from splitlab.telegram_bot import build_dispatcher

    subscriptions = Subscriptions()
    subscriptions.subscribe = AsyncMock(side_effect=[RuntimeError("private-marker"), False, True])
    answer = AsyncMock()
    monkeypatch.setattr(Message, "answer", answer)

    async def scenario():
        dispatcher = build_dispatcher("https://demo.example.org/?source=telegram", subscriptions)
        async with aiogram.Bot(TOKEN) as bot:
            for i in range(3):
                await dispatcher.feed_update(bot, Update.model_validate({"update_id": i, "message": {
                    "message_id": i + 1, "date": 1700000000, "text": "/notify",
                    "chat": {"id": 123, "type": "private"},
                    "from": {"id": 123, "first_name": "Demo", "is_bot": False},
                }}))

    asyncio.run(scenario())
    failed, missing, enabled = [c.args[0] for c in answer.await_args_list]
    assert "private-marker" not in failed and "Повтори /notify" in failed
    assert "Привязать Telegram" in missing
    assert "включены" in enabled


def test_paired_purchase_survives_restart(tmp_path, monkeypatch):
    pytest.importorskip("aiogram")
    monkeypatch.setattr(api, "settings", replace(api.settings, telegram_bot_token=TOKEN))
    db = tmp_path / "paired-restart.sqlite3"
    root = "/api/v1/"

    def login(client, route, payload):
        token = client.post(root + "auth/" + route, json=payload).json()["access_token"]
        return {"Authorization": "Bearer " + token}

    def snapshot(client, headers):
        result = {}
        for path in ("users/me/profile", "users/me/telegram", "wallets/me", "orders",
                     "wallets/me/transactions", "payments", "installments"):
            response = client.get(root + path, headers=headers)
            assert response.status_code == 200
            result[path] = response.json()
        return result

    with TestClient(api.create_app(db, auth_secret_key="a"*48)) as client:
        body = {"username": "restart_owner", "password": "synthetic password"}
        assert client.post(root + "auth/register", json=body).status_code == 201
        web = login(client, "login", body)
        assert client.post(root + "users/me/telegram", headers=web, json=signed("link")).status_code == 200
        version = client.get(root + "users/me/profile", headers=web).json()["version"]
        client.patch(root + "users/me", headers=web, json={"version": version, "display_name": "Demo"}).raise_for_status()
        client.post(root + "wallets/me/topup", headers=web,
                    json={"amount": "8000.00", "idempotency_key": "sync-credit"}).raise_for_status()
        mini = login(client, "telegram", signed("open"))
        assert snapshot(client, mini) == snapshot(client, web)
        order = client.post(root + "underwriting/applications", headers={**mini, "Idempotency-Key": "sync-order"},
                            json={"product_id": "headphones", "profile": {
                                "income": "90000.00", "monthly_expenses": "35000.00",
                                "existing_obligations": "10000.00"}}).json()["order"]
        installments = order["payment_plan"]["installments"]
        assert len(installments) == 4
        first = installments[0]["installment_id"]
        payment = client.post(root + f"installments/{first}/pay", json={},
                              headers={**web, "Idempotency-Key": "sync-pay"}).json()
        assert payment["wallet_balance"] == "6000.00"
        before = snapshot(client, web)
        assert before == snapshot(client, mini)
        assert before["users/me/profile"]["display_name"] == "Demo"
        assert before["users/me/telegram"]["linked"]
        assert before["wallets/me/transactions"]["total"] == 2
        assert before["payments"]["total"] == before["orders"]["total"] == 1

    with TestClient(api.create_app(db, auth_secret_key="a"*48)) as client:
        assert snapshot(client, login(client, "telegram", signed("reopen"))) == before


def test_telegram_login_clock_skew_and_disabled_user(tmp_path, monkeypatch):
    pytest.importorskip("aiogram")
    from splitlab.models import User

    monkeypatch.setattr(api, "settings", replace(api.settings, telegram_bot_token=TOKEN))
    with TestClient(api.create_app(tmp_path / "skew.sqlite3", auth_secret_key="a" * 48)) as client:
        pair = "/api/v1/users/me/telegram"
        login = "/api/v1/auth/telegram"
        body = {"username": "skew_owner", "password": "synthetic password"}
        assert client.post("/api/v1/auth/register", json=body).status_code == 201
        token = client.post("/api/v1/auth/login", json=body).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        assert client.post(pair, headers=headers, json=signed("pair")).status_code == 200

        # Small negative clock skew (<= 30s) succeeds during immediate auto-login.
        skew_ok = client.post(login, json=signed("skew_ok", age=-25))
        assert skew_ok.status_code == 200
        assert skew_ok.json()["access_token"]

        # Far-future auth_date and expired auth_date are rejected.
        future = client.post(login, json=signed("future", age=-31))
        assert future.status_code == 400
        assert future.json()["error"]["code"] == "TELEGRAM_INVALID"
        expired = client.post(login, json=signed("expired_edge", age=301))
        assert expired.status_code == 400
        assert expired.json()["error"]["code"] == "TELEGRAM_INVALID"

        # Disabled linked user cannot obtain a new token via Telegram auto-login.
        @client.app.post("/test-disable-user")
        async def disable_user():
            await User.filter(username="skew_owner").update(is_active=False)
            return {"disabled": True}

        assert client.post("/test-disable-user").status_code == 200
        disabled = client.post(login, json=signed("after_disable"))
        assert disabled.status_code == 401
