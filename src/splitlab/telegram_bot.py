"""Telegram commands for the SplitLab educational demo."""

import asyncio
import os
from ipaddress import ip_address
from urllib.parse import urlsplit

from dotenv import load_dotenv

from splitlab.risk import calculate_limit
from splitlab.showcase import walkthrough


def webapp_url(value: str) -> str:
    """Only serve the root of a public HTTPS origin. Never forward secrets."""
    parts = urlsplit(value.strip())
    host = parts.hostname or ""
    if (
        parts.scheme != "https" or not host or parts.username is not None
        or parts.path not in ("", "/") or parts.query or parts.fragment
        or parts.port not in (443, None) or "\\" in value
        or any(c.isspace() for c in value.strip())
    ):
        raise ValueError("Expected an HTTPS origin without a path, credentials or parameters")
    try:
        address = ip_address(host)
    except ValueError:
        if "." not in host or host.rstrip(".").endswith((".localhost", ".local")) or host == "localhost.":
            raise ValueError("Expected a public hostname") from None
    else:
        if not address.is_global:
            raise ValueError("Local addresses cannot open a Mini App")
    return f"https://{parts.netloc}/?source=telegram"


def launch_button(url):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

    button = InlineKeyboardButton(text="Открыть SplitLab", web_app=WebAppInfo(url=url))
    return InlineKeyboardMarkup(inline_keyboard=[[button]])


async def demo(message):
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


def build_dispatcher(url=None, subscriptions=None):
    from aiogram import Dispatcher, F
    from aiogram.filters import Command

    from aiogram.fsm.storage.memory import SimpleEventIsolation

    dispatcher = Dispatcher(events_isolation=SimpleEventIsolation())

    async def guide(message):
        private = message.chat.type == "private"
        text = (
            "SplitLab · учебная рассрочка\n\n"
            "/demo — пример расчёта без регистрации\n"
            "/tour — показать покупку по шагам\n"
            "/next · /progress · /reset — демонстрация\n"
            "/project — код и результаты проверок\n"
            "/help — список команд\n"
            "Используй только вымышленные данные. Реальных списаний нет."
        )
        if private and subscriptions is not None:
            text += "\n/notify — включить напоминания после привязки\n/stop — отключить"
        if url and private:
            text += "\n\nНажми «Открыть SplitLab» и войди или создай учебный аккаунт."
        elif url:
            text += "\n\nДля запуска приложения отправь /start боту в личном чате."
        await message.answer(text, reply_markup=launch_button(url) if url and private else None)

    async def tour(message, state, command):
        steps = walkthrough()
        index = (await state.get_data()).get("step", 0)
        if command.command in ("tour", "reset"):
            index = 0
        if command.command == "next":
            index = min(index + 1, len(steps) - 1)
        await state.update_data(step=index)
        hint = "/next — дальше" if index + 1 < len(steps) else "/reset — сначала"
        await message.answer(f"Учебный пример · {index + 1}/{len(steps)}\n{steps[index]}\n\n{hint}")

    async def project(message):
        await message.answer(
            "SplitLab · история изменений и фактические результаты проверок\n"
            "https://github.com/Junkieinmymind/SplitLaboratory/blob/main/docs/PROJECT_BOARD.md\n"
            "https://github.com/Junkieinmymind/SplitLaboratory/actions"
        )

    async def notifications(message, bot, command):
        if subscriptions is None:
            await message.answer("Для напоминаний нужен совместный запуск сервера и бота.")
        elif command.command == "stop":
            subscriptions.chats.pop(message.chat.id, None)
            await message.answer("Уведомления отключены.")
        elif await subscriptions.subscribe(bot, message.chat.id):
            await message.answer("Напоминания включены до перезапуска бота. Отключить — /stop.")
        else:
            await message.answer("Сначала открой приложение и привяжи Telegram в профиле.")

    dispatcher.message.register(tour, Command("tour", "reset", "next", "progress"), F.chat.type == "private")
    dispatcher.message.register(project, Command("project"))
    dispatcher.message.register(notifications, Command("notify", "stop"), F.chat.type == "private")
    dispatcher.message.register(guide, Command("start", "help", "app"))
    dispatcher.message.register(demo, Command("demo"))
    dispatcher.message.register(guide, F.chat.type == "private", F.text.startswith("/"))
    return dispatcher


def create_bot(*, require_webapp=False, subscriptions=None):
    load_dotenv(".env", override=False, interpolate=False)
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN in .env")
    raw = os.getenv("TELEGRAM_WEBAPP_URL", "").strip()
    if require_webapp and not raw:
        raise SystemExit("Set TELEGRAM_WEBAPP_URL to the public HTTPS origin of SplitLab")
    try:
        url = webapp_url(raw) if raw else None
    except ValueError:
        raise SystemExit("Invalid TELEGRAM_WEBAPP_URL. Use https://your-public-host without a path.") from None
    try:
        from aiogram import Bot
        from aiogram.utils.token import TokenValidationError
    except ImportError:
        raise SystemExit("Run with uv run --locked --extra telegram python -m splitlab.telegram_bot") from None
    try:
        bot = Bot(token=token)
    except TokenValidationError:
        raise SystemExit("Invalid TELEGRAM_BOT_TOKEN") from None
    return bot, build_dispatcher(url, subscriptions)


async def main():
    bot, dispatcher = create_bot()
    await dispatcher.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
