"""Optional Telegram demo bot. Install the telegram extra and set TELEGRAM_BOT_TOKEN."""

from __future__ import annotations

import asyncio

from splitlab.config import settings
from splitlab.risk import calculate_limit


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
        decision = calculate_limit(
            income=90_000,
            monthly_expenses=35_000,
            existing_obligations=10_000,
            history="no_history",
            requested_amount=10_000,
        )

        def format_rubles(value: int) -> str:
            return f"{value:,}".replace(",", " ")

        status = "проходит" if decision.approved else "не проходит"
        await message.answer(
            "Демо-сценарий: доход 90 000 ₽, расходы 35 000 ₽, обязательства "
            "10 000 ₽; истории платежей нет. "
            f"Свободный доход — {format_rubles(decision.disposable_income)} ₽, "
            f"базовый лимит — {format_rubles(decision.baseline_limit)} ₽, "
            f"коэффициент истории — {decision.history_multiplier}, "
            f"итоговый лимит — {format_rubles(decision.approved_limit)} ₽. "
            f"Запрошено {format_rubles(decision.requested_amount)} ₽ — покупка {status}. "
            "Это пример учебной модели; реальные платежи не выполняются."
        )

    try:
        await dispatcher.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
