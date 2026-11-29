"""Optional Telegram demo bot. Install the telegram extra and set TELEGRAM_BOT_TOKEN."""

from __future__ import annotations

import asyncio

from splitlab.config import settings


async def main() -> None:
    if not settings.telegram_bot_token:
        raise RuntimeError("Set TELEGRAM_BOT_TOKEN in your .env file")

    try:
        from aiogram import Bot, Dispatcher
        from aiogram.filters import Command, CommandStart
        from aiogram.types import Message
    except ImportError as exc:
        raise RuntimeError('Install the optional dependency: pip install -e ".[telegram]"') from exc

    bot = Bot(token=settings.telegram_bot_token)
    dispatcher = Dispatcher()

    @dispatcher.message(CommandStart())
    async def start(message: Message) -> None:
        await message.answer(
            "Привет! Я SplitLab — учебный BNPL-симулятор.\n"
            "Команда /demo показывает пример расчёта. Реальных займов и платежей здесь нет."
        )

    @dispatcher.message(Command("demo"))
    async def demo(message: Message) -> None:
        await message.answer(
            "Демо-сценарий: доход 90 000 ₽, расходы 35 000 ₽, обязательства "
            "10 000 ₽, история без просрочек. Свободный доход — 45 000 ₽, "
            "базовый лимит — 13 500 ₽, итоговый лимит — 10 100 ₽ после "
            "коэффициента 0,75 и округления вниз. Это пример учебной модели."
        )

    try:
        await dispatcher.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
