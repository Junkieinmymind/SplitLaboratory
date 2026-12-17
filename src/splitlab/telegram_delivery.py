"""Opt-in private notifications available only alongside the running web app."""

import asyncio
import logging
from time import monotonic

from tortoise.transactions import in_transaction

from splitlab.bnpl import get_wallet
from splitlab.models import Reminder, TelegramLink
from splitlab.telegram_access import fingerprint
from splitlab.timeline import refresh_schedule

logger = logging.getLogger(__name__)


async def pending_preview(owner):
    """Read both amounts in one snapshot. Never infer affordability from a partial list."""
    async with in_transaction():
        rows = await _pending_rows(owner)
        if not rows or len(rows) > 5:
            return rows, None
        balance = (await get_wallet(owner))["balance_minor"]
        return rows, max(0, sum(amount for _, amount, _ in rows) - balance)


async def _pending_rows(owner):
    # One extra row signals that the Mini App has more payments to show.
    return await Reminder.filter(
        user_id=owner, status="pending", channel="inapp", installment__plan__user_id=owner,
        installment__plan__order__status="active", installment__status__in=["pending", "overdue"],
    ).order_by("installment__due_date", "reminder_id").limit(6).values_list(
        "installment__due_date", "installment__amount_minor", "kind"
    )


class Subscriptions:
    def __init__(self):
        # A restart is a fresh opt-in. Do not retain raw chat identifiers in SQLite.
        self.chats = {}
        self.webapp_url = None
        self._retry_at = 0.0

    def is_subscribed(self, chat_id, link):
        current = self.chats.get(chat_id)
        return current is not None and current[:2] == (link.user_id, link.created_at)

    async def subscribe(self, bot, chat_id):
        identity = fingerprint(bot.token, chat_id)
        link = await TelegramLink.filter(identity=identity, user__is_active=True, user__role="user").first()
        if not link:
            return False
        if not self.is_subscribed(chat_id, link):
            self.chats[chat_id] = (link.user_id, link.created_at, set())
        return True

    async def tick(self, bot):
        if monotonic() < self._retry_at:
            return
        for chat_id, subscription in list(self.chats.items()):
            owner, created, delivered = subscription
            try:
                async def still_subscribed():
                    linked = await TelegramLink.filter(
                        identity=fingerprint(bot.token, chat_id), user_id=owner,
                        user__is_active=True, user__role="user", created_at=created,
                    ).exists()
                    if self.chats.get(chat_id) is not subscription:
                        return False
                    if not linked:
                        self.chats.pop(chat_id, None)
                    return linked

                if not await still_subscribed():
                    continue
                await refresh_schedule(owner)
                alerts = await Reminder.filter(user_id=owner, status="pending", channel="inapp")
                delivered.intersection_update(item.reminder_id for item in alerts)
                for item in alerts:
                    if self.chats.get(chat_id) is not subscription:
                        break
                    if item.reminder_id not in delivered:
                        if not await Reminder.filter(reminder_id=item.reminder_id, status="pending").exists():
                            continue
                        # /stop or unlink may have arrived while awaiting database reads.
                        if not await still_subscribed():
                            break
                        options = dict(protect_content=True)
                        if self.webapp_url:
                            from splitlab.telegram_shop import payment_link

                            options["reply_markup"] = payment_link(self.webapp_url)
                        from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter

                        try:
                            await bot.send_message(chat_id, item.message_text, **options)
                        except TelegramForbiddenError:
                            # A new opt-in may have replaced this subscription during the request.
                            if self.chats.get(chat_id) is subscription:
                                self.chats.pop(chat_id, None)
                            break
                        except TelegramRetryAfter as exc:
                            self._retry_at = monotonic() + exc.retry_after
                            logger.warning("Telegram reminder delivery paused for %s seconds.", exc.retry_after)
                            return
                        delivered.add(item.reminder_id)
            except Exception:
                logger.warning("Notification unavailable. Retrying at the next interval.")

    async def run(self, bot):
        while True:
            await self.tick(bot)
            await asyncio.sleep(60)
