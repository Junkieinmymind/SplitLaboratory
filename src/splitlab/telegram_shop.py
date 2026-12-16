"""Private, read-only catalogue and interactive example. No account data enters chat."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

from splitlab.bnpl import split_amount_into_four
from splitlab.models import Product
from splitlab.explanations import explain_async
from tortoise.exceptions import OperationalError
from splitlab.money import format_money
from splitlab.risk import calculate_limit_minor


@dataclass(frozen=True)
class Item:
    key: str
    name: str
    price: int

    @property
    def stamp(self):
        value = json.dumps([self.key, self.name, self.price])
        return hashlib.sha256(value.encode()).hexdigest()[:16]


def rub(amount):
    whole, fraction = format_money(amount).split(".")
    return f"{int(whole):,}".replace(",", " ") + ("," + fraction if fraction != "00" else "") + " ₽"


async def get_item(index, live):
    if live:
        query = Product.filter(is_active=True, price_minor__gte=4)
        count = await query.count()
        if index >= count:
            return None, count
        rows = await query.order_by("category", "name", "product_id").offset(index).limit(1)
        if not rows:
            return None, count
        row = rows[0]
        return Item(row.product_id, row.name, row.price_minor), count
    path = Path(__file__).with_name("data") / "products.json"
    products = json.loads(path.read_text(encoding="utf-8"))
    if index >= len(products):
        return None, len(products)
    row = products[index]
    return Item(row["id"], row["name"], row["price"] * 100), len(products)


def payment_link(url):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text="Мои платежи", web_app=WebAppInfo(url=url + "&section=payments"),
    )]])


def _example(item):
    return calculate_limit_minor(9_000_000, 3_500_000, 1_000_000, "no_history", item.price)


def card(item, index, count, url, paid=None):
    amounts = split_amount_into_four(item.price)
    title = f"{item.name} · {rub(item.price)}"
    rows = []

    def step(label, number):
        return InlineKeyboardButton(
            text=label, callback_data=f"trial:{index}:{number}:{item.stamp}"
        )

    if paid is None:
        schedule = " + ".join(map(rub, amounts))
        text = (f"Каталог · {index + 1}/{count}\n\n{title}\n"
                f"Четыре еженедельных взноса\n{schedule}\n\n"
                "В примере используются вымышленные данные. Баланс аккаунта не изменится.")
        if count > 1:
            rows.append([
                InlineKeyboardButton(text="← Назад", callback_data=f"shop:{(index-1) % count}"),
                InlineKeyboardButton(text="Дальше →", callback_data=f"shop:{(index+1) % count}"),
            ])
        rows.append([step("Попробовать рассрочку", 0)])
    else:
        decision = _example(item)
        text = (f"Учебный пример · {title}\n\nДоход 90 000 ₽, расходы 35 000 ₽, "
                "другие обязательства 10 000 ₽. Истории платежей нет.\n"
                f"Лимит по этим данным — {rub(decision.approved_limit_minor)}.\n\n")
        if not decision.approved:
            text += "Цена выше лимита. Попробуй выбрать товар дешевле."
        else:
            text += (f"Внесено {paid} из 4 · {rub(sum(amounts[:paid]))}\n"
                     f"Осталось внести {rub(sum(amounts[paid:]))}.")
            if paid < 4:
                rows.append([step(f"Внести {rub(amounts[paid])} в примере", paid + 1)])
            else:
                text += "\nВсе четыре взноса внесены. Рассрочка закрыта."
                rows.append([step("Пройти ещё раз", 0)])
        text += "\n\nЭто тренировка. Заказ и списания в аккаунте не создаются."
        rows.append([InlineKeyboardButton(text="Почему такое решение?",
                                          callback_data=f"why:{index}:{item.stamp}")])
        rows.append([InlineKeyboardButton(text="К товару", callback_data=f"shop:{index}")])
    if url:
        target = url + "&" + urlencode({"product": item.key})
        rows.append([InlineKeyboardButton(text="Открыть товар в SplitLab",
                                          web_app=WebAppInfo(url=target))])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def register_shop(dispatcher, url, live):
    from aiogram import F
    from aiogram.filters import Command

    async def show(message, index, trial=None, edit=False, explain=False):
        try:
            item, count = await get_item(index, live)
        except (OSError, ValueError, RuntimeError, OperationalError):
            await message.answer("Каталог временно недоступен. Повтори /catalog позже.")
            return
        if not item or (trial and item.stamp != trial[-1]):
            await message.answer("Каталог изменился. Открой /catalog заново." if count else
                                 "В каталоге пока нет доступных товаров.")
            return
        if explain:
            decision = _example(item)
            explanation, source = await explain_async(decision.to_dict())
            label = "GigaChat" if source == "gigachat" else "шаблон SplitLab"
            verdict = "одобрено" if decision.approved else "отказ"
            await message.answer(
                f"Учебный пример · {item.name}\n"
                f"Решение SplitLab — {verdict}. Лимит — {rub(decision.approved_limit_minor)}.\n\n"
                f"{explanation}\n\nПояснение — {label}. Это расчёт для примера.",
                disable_web_page_preview=True,
            )
            return
        text, markup = card(item, index, count, url, int(trial[0]) if trial else None)
        if edit:
            try:
                await message.edit_text(text, reply_markup=markup)
                return
            except TelegramBadRequest as exc:
                if "message is not modified" in exc.message.lower():
                    return
        await message.answer(text, reply_markup=markup)

    async def catalogue(message):
        await show(message, 0)

    async def navigate(query):
        await query.answer()
        if not isinstance(query.message, Message) or query.message.chat.type != "private":
            return
        action, index, *trial = query.data.split(":")
        await show(query.message, int(index), trial, edit=True, explain=action == "why")

    async def payments(message):
        if url:
            await message.answer("Войди в SplitLab, чтобы проверить график и выбрать взнос.",
                                 reply_markup=payment_link(url))
        else:
            await message.answer("Приложение не подключено. Для тренировки открой /catalog.")

    dispatcher.message.register(catalogue, Command("catalog"), F.chat.type == "private")
    dispatcher.message.register(payments, Command("payments"), F.chat.type == "private")
    dispatcher.callback_query.register(
        navigate, F.data.regexp(r"^(shop:[0-9]{1,8}|why:[0-9]{1,8}:[a-f0-9]{16}|trial:[0-9]{1,8}:[0-4]:[a-f0-9]{16})$")
    )
