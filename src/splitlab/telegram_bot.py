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
    return InlineKeyboardMarkup(inline_keyboard=[
        [button],
        [InlineKeyboardButton(text="Посмотреть пример без входа", callback_data="tour:0")],
        [InlineKeyboardButton(text="Выбрать товар", callback_data="shop:0"),
         InlineKeyboardButton(text="Мои платежи", web_app=WebAppInfo(url=url + "&section=payments"))],
    ])


def tour_page(index, url):
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

    steps = walkthrough()
    index = max(0, min(index, len(steps) - 1))
    row = []
    if index:
        row.append(InlineKeyboardButton(text="← Назад", callback_data=f"tour:{index - 1}"))
    if index + 1 < len(steps):
        row.append(InlineKeyboardButton(text="Дальше →", callback_data=f"tour:{index + 1}"))
    else:
        row.append(InlineKeyboardButton(text="Сначала", callback_data="tour:0"))
    rows = [row]
    if url:
        rows.append([InlineKeyboardButton(text="Открыть SplitLab", web_app=WebAppInfo(url=url))])
    text = f"Пример рассрочки · шаг {index + 1}/{len(steps)}\n\n{steps[index]}"
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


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


async def linked_snapshot(token, chat_id, read):
    from splitlab.models import TelegramLink
    from splitlab.telegram_access import fingerprint
    from splitlab.timeline import refresh_schedule

    filters = {"identity": fingerprint(token, chat_id), "user__is_active": True, "user__role": "user"}
    link = await TelegramLink.filter(**filters).first()
    if not link:
        return None
    await refresh_schedule(link.user_id)
    result = await read(link.user_id)
    # The account may have been unlinked or replaced while reading the schedule.
    if await TelegramLink.filter(**filters, user_id=link.user_id, created_at=link.created_at).exists():
        return link, result
    return None


async def linked_summary(token, chat_id):
    from splitlab.payment_summary import payment_totals

    snapshot = await linked_snapshot(token, chat_id, payment_totals)
    return snapshot[1] if snapshot else None


def reminder_text(rows, enabled, shortage):
    from splitlab.money import format_money

    lines = ["Учебные платежи · просрочки и ближайшие 2 дня"]
    if not rows:
        lines.append("Сейчас напоминаний нет. Весь график — /payments.")
    for day, amount, kind in rows[:5]:
        label = "Просрочено" if kind == "overdue" else "К оплате"
        lines.append(f"{label} · {day:%d.%m.%Y} · {format_money(amount)} ₽")
    if len(rows) > 5:
        lines.append("Показаны первые 5 взносов. Остальные — /payments.")
    elif rows and shortage is not None:
        if shortage:
            lines.append(f"На эти взносы в учебном кошельке не хватает {format_money(shortage)} ₽.")
        else:
            lines.append("В учебном кошельке хватает средств на эти взносы. Оплата вручную.")
    lines.append("Уведомления включены до перезапуска. Отключить — /stop." if enabled
                 else "Уведомления выключены. Включить — /notify.")
    return "\n".join(lines)


def own_chat(message):
    return bool(message.from_user and message.from_user.id == message.chat.id
                and not getattr(message, "business_connection_id", None))


def summary_text(stats):
    if not stats["total"]:
        return "Пока нет взносов. Оформи учебную покупку в SplitLab. Тренировка /catalog в график не входит."
    lines = [
        "Мои учебные платежи",
        f"Оплачено {stats['paid']} из {stats['total']} · {stats['paid_amount']} ₽",
        f"Осталось внести {stats['outstanding']} ₽",
    ]
    if stats["paid"]:
        lines.append(f"Вовремя {stats['paid_on_time']} из {stats['paid']} оплаченных ({stats['on_time_percent']}%)")
    if stats["next_due"]:
        label = "Ближайший платёж"
        if stats["overdue"]:
            lines.append(f"Просрочено взносов — {stats['overdue']}")
            label = "Старейший долг"
        lines.append(f"{label} · {stats['next_due']:%d.%m.%Y} · {stats['next_total']} ₽")
    else:
        lines.append("Все взносы оплачены.")
    return "\n".join(lines)


def build_dispatcher(url=None, subscriptions=None):
    from aiogram import Dispatcher, F
    from aiogram.filters import Command

    from aiogram.fsm.storage.memory import SimpleEventIsolation

    from splitlab.telegram_shop import register_shop

    dispatcher = Dispatcher(events_isolation=SimpleEventIsolation())
    register_shop(dispatcher, url, live=subscriptions is not None)
    if subscriptions is not None:
        subscriptions.webapp_url = url

    async def guide(message, command=None):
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
        if private and url and command and command.command in ("start", "app"):
            text = (
                "SplitLab · учебная рассрочка\n\n"
                "Выбери товар и посмотри, как распределятся четыре платежа. "
                "Деньги виртуальные. Используй вымышленные данные.\n\n"
                "Начни с примера или выбери товар и попробуй внести четыре взноса в чате. "
                "Для своей покупки открой приложение.\n\n"
                "/demo — расчёт лимита · /help — все команды"
            )
            if subscriptions is not None:
                text += "\n/advice — что делать дальше\n/summary — мои взносы после привязки\n/reminders — напоминания и подписка"
            await message.answer(text, reply_markup=launch_button(url))
            return
        if private:
            text += "\n/catalog — товары и тренировка\n/payments — открыть график платежей"
        if private and subscriptions is not None:
            text += "\n/advice — что делать дальше\n/summary — мои взносы и остаток"
            text += "\n/reminders — ближайшие взносы и статус уведомлений"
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
        text, keyboard = tour_page(index, url)
        await message.answer(text, reply_markup=keyboard)

    async def navigate(query, state):
        from aiogram.exceptions import TelegramBadRequest
        from aiogram.types import Message

        message = query.message
        if not isinstance(message, Message) or message.chat.type != "private":
            await query.answer()
            return
        index = int(query.data.split(":")[1])
        if index >= len(walkthrough()):
            await query.answer("Открой пример заново командой /tour")
            return
        await query.answer()
        text, keyboard = tour_page(index, url)
        if message.text != text:
            try:
                await message.edit_text(text, reply_markup=keyboard)
            except TelegramBadRequest as exc:
                if "message is not modified" not in exc.message.lower():
                    await message.answer(text, reply_markup=keyboard)
        await state.update_data(step=index)

    dispatcher.callback_query.register(navigate, F.data.regexp(r"^tour:[0-9]{1,2}$"))

    async def project(message):
        await message.answer(
            "SplitLab · история изменений и фактические результаты проверок\n"
            "https://github.com/Junkieinmymind/SplitLaboratory/blob/main/docs/PROJECT_BOARD.md\n"
            "https://github.com/Junkieinmymind/SplitLaboratory/actions"
        )

    async def summary(message, bot, command):
        from splitlab.telegram_advice import next_step
        from splitlab.telegram_delivery import pending_preview
        from splitlab.telegram_shop import payment_link

        if not own_chat(message):
            return
        if subscriptions is None:
            await message.answer("Для личной сводки нужен совместный запуск сервера и бота. Пример доступен в /tour.")
            return
        advice = command.command == "advice"
        preview = command.command == "reminders"
        try:
            if advice:
                data = await linked_snapshot(bot.token, message.chat.id, next_step)
            elif preview:
                data = await linked_snapshot(bot.token, message.chat.id, pending_preview)
            else:
                data = await linked_summary(bot.token, message.chat.id)
        except Exception:
            await message.answer(f"Не удалось обновить график. Попробуй /{command.command} ещё раз.")
            return
        if data is None:
            await message.answer(
                f"Открой SplitLab → Профиль → Привязать Telegram. Затем отправь /{command.command}.",
                reply_markup=launch_button(url) if url else None,
            )
            return
        if advice:
            _, (step, show_payments) = data
            text = "SplitLab · учебная подсказка\n" + step
        elif preview:
            show_payments = True
            link, (rows, shortage) = data
            text = reminder_text(rows, subscriptions.is_subscribed(message.chat.id, link), shortage)
        else:
            text = summary_text(data)
            show_payments = bool(data["total"])
        keyboard = payment_link if show_payments else launch_button
        await message.answer(text, protect_content=True, reply_markup=keyboard(url) if url else None)

    async def notifications(message, bot, command):
        if not own_chat(message):
            return
        if subscriptions is None:
            await message.answer("Для напоминаний нужен совместный запуск сервера и бота.")
        elif command.command == "stop":
            subscriptions.chats.pop(message.chat.id, None)
            await message.answer("Уведомления отключены.")
        else:
            try:
                enabled = await subscriptions.subscribe(bot, message.chat.id)
            except Exception:
                await message.answer("Не удалось проверить подписку. Повтори /notify чуть позже.")
                return
            if not enabled:
                await message.answer(
                    "Открой SplitLab → Профиль → Привязать Telegram. Затем отправь /notify.",
                    reply_markup=launch_button(url) if url else None,
                )
                return
            await message.answer("Напоминания включены до перезапуска бота. Проверить — /reminders. Отключить — /stop.")

    dispatcher.message.register(tour, Command("tour", "reset", "next", "progress"), F.chat.type == "private")
    dispatcher.message.register(project, Command("project"))
    dispatcher.message.register(summary, Command("summary", "reminders", "advice"), F.chat.type == "private")
    dispatcher.message.register(notifications, Command("notify", "stop"), F.chat.type == "private")
    dispatcher.message.register(guide, Command("start", "help", "app"))
    dispatcher.message.register(demo, Command("demo"))
    dispatcher.message.register(guide, F.chat.type == "private", F.text.startswith("/"))
    return dispatcher


async def respect_polling_limit(make_request, bot, method):
    """Wait for Telegram's cooldown before the dispatcher retries getUpdates."""
    from aiogram.exceptions import TelegramRetryAfter
    from aiogram.methods import GetUpdates

    try:
        return await make_request(bot, method)
    except TelegramRetryAfter as exc:
        if isinstance(method, GetUpdates):
            await asyncio.sleep(exc.retry_after)
        raise


def polling_monitor():
    """Report transport transitions once per session, including empty long polls."""
    from aiogram.methods import GetUpdates

    connected = None

    async def monitor(make_request, bot, method):
        nonlocal connected
        if not isinstance(method, GetUpdates):
            return await make_request(bot, method)

        try:
            result = await respect_polling_limit(make_request, bot, method)
        except Exception as exc:
            if connected is not False:
                print(f"Telegram getUpdates failed ({type(exc).__name__})", flush=True)
                connected = False
            raise
        if connected is not True:
            print("Telegram getUpdates ready" if connected is None else "Telegram getUpdates recovered", flush=True)
            connected = True
        return result

    return monitor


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
    bot.session.middleware(polling_monitor())
    return bot, build_dispatcher(url, subscriptions)


async def main():
    bot, dispatcher = create_bot()
    await dispatcher.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
