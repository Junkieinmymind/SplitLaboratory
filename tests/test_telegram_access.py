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

        result = c.post("/api/v1/underwriting/applications", headers=h, json={
            "product_id": "headphones", "first_due_date": datetime.now(UTC).date().isoformat(),
            "profile": {"income": "90000.00", "monthly_expenses": "35000.00", "existing_obligations": "0.00"},
        })
        assert result.status_code == 201
        bot = AsyncMock()
        bot.token = TOKEN
        subscribers = Subscriptions()
        subscribers.webapp_url = "https://demo.example.org/?source=telegram"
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
        keyboard = bot.send_message.await_args.kwargs["reply_markup"]
        assert keyboard.inline_keyboard[0][0].web_app.url == subscribers.webapp_url + "&section=payments"
        assert c.delete(pair, headers=h).status_code == 200
        assert c.get(pair, headers=h).json() == {"linked": False}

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
