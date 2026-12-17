"""Run an isolated Sber 2 purchase through FastAPI. No live server is needed."""

import argparse
import os
import secrets
from datetime import UTC, datetime, timedelta
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

START = datetime(2032, 2, 22, 12, tzinfo=UTC)
PROFILE = {"income": "90000.00", "monthly_expenses": "35000.00", "existing_obligations": "10000.00"}


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def replay(client, clock):
    steps = []
    day = START

    def record(title, value, detail):
        steps.append((day.strftime("%d.%m.%Y"), title, value, detail))

    def call(path, body=None, *, auth=None, key=None):
        headers = dict(auth or {})
        if key:
            headers["Idempotency-Key"] = key
        url = "/api/v1/" + path
        response = (client.get(url, headers=headers) if body is None
                    else client.post(url, json=body, headers=headers))
        check(response.is_success, f"{path.split('/')[0]} returned HTTP {response.status_code}")
        return response.json()

    def register(name):
        body = {"username": name, "password": secrets.token_hex(16)}
        call("auth/register", body)
        token = call("auth/login", body)["access_token"]
        return {"Authorization": f"Bearer {token}"}

    owner, control = register("demo_buyer"), register("demo_control")
    uid = call("auth/me", auth=owner)["user_id"]

    def move(offset):
        nonlocal day
        day = START + timedelta(days=offset)
        clock[uid] = day

    def apply(product):
        return call("underwriting/applications", {"product_id": product, "profile": PROFILE}, auth=owner)

    def limit(user):
        return call("underwriting/me/limit", PROFILE, auth=user)

    def alerts(user):
        return call("reminders?status=pending", auth=user)["items"]

    products = {p["product_id"]: p for p in call("products", auth=owner)["items"]}
    check(products["monitor"]["price"] == "18000.00" and products["headphones"]["price"] == "8000.00",
          "Catalogue prices changed")
    rejected = apply("monitor")
    check(rejected["order"] is None and rejected["decision"]["limit"] == "10100.00"
          and rejected["decision"]["reason_code"] == "requested_amount_exceeds_limit", "Unexpected refusal")
    record("Монитор за 18 000 ₽", "Отказ", rejected["explanation"])
    accepted = apply("headphones")
    order = accepted["order"]
    parts = order["payment_plan"]["installments"]
    check([part["due_date"] for part in parts] == [
        (START + timedelta(days=n)).date().isoformat() for n in (7, 14, 21, 28)
    ] and all(part["amount"] == "2000.00" for part in parts), "Invalid schedule")
    call("wallets/me/topup", {"amount": "8000.00", "idempotency_key": "demo-credit"}, auth=owner)
    record("Наушники за 8 000 ₽", "4 × 2 000 ₽", accepted["explanation"] + " Взносы каждые семь дней.")

    def pay(index, expected):
        path = "installments/" + parts[index]["installment_id"] + "/pay"
        result = call(path, {}, auth=owner, key=f"part-{index}")
        check(result["installment_status"] == expected, "Unexpected payment status")
        return result

    move(7)
    first = pay(0, "paid")
    check(first["wallet_balance"] == "6000.00", "First debit mismatch")
    record("Первый взнос вовремя", "Осталось 6 000 ₽", "Первый срок пришёлся на 29 февраля.")
    move(12)
    rows = alerts(owner)
    check(len(rows) == 1 and rows[0]["kind"] == "upcoming"
          and rows[0]["installment_id"] == parts[1]["installment_id"], "Upcoming reminder missing")
    record("До второго взноса", "2 дня", rows[0]["message_text"])
    move(15)
    rows = alerts(owner)
    check(len(rows) == 1 and rows[0]["kind"] == "overdue"
          and rows[0]["installment_id"] == parts[1]["installment_id"], "Overdue reminder missing")
    blocked = apply("headphones")
    check(blocked["order"] is None and blocked["decision"]["reason_code"] == "OVERDUE_ACTIVE"
          and limit(owner)["blocked_by_overdue"], "Overdue purchase was not blocked")
    record("Второй взнос просрочен", "Покупка заблокирована", rows[0]["message_text"] + " " + blocked["explanation"])
    pay(1, "paid_late")
    check(pay(1, "paid_late")["already_processed"], "Retry was not recognised")
    after = limit(owner)
    check(not alerts(owner) and not after["blocked_by_overdue"] and after["available_limit"] == "5400.00",
          "Incorrect limit after repayment")
    record("Просрочка погашена", "Лимит 5 400 ₽", "Блокировка снята. При той же анкете история задержки снизила лимит относительно исходных 10 100 ₽.")
    for offset, index in [(21, 2), (28, 3)]:
        move(offset)
        pay(index, "paid")
    summary = call("users/me/summary", auth=owner)
    debits = call("wallets/me/transactions?kind=payment", auth=owner)
    check(debits["total"] == 4 and [row["amount"] for row in debits["items"]] == ["-2000.00"] * 4
          and call("wallets/me", auth=owner)["balance"] == "0.00", "Ledger mismatch")
    check(summary["on_time_percent"] == 75 and summary["paid_late"] == 1 and not alerts(owner)
          and call("orders/" + order["order_id"], auth=owner)["status"] == "completed", "Order did not close")
    check(not alerts(control) and call("orders", auth=control)["total"] == 0
          and limit(control)["available_limit"] == "10100.00", "Control account changed")
    record("Заказ закрыт", "3 из 4 вовремя", "Четыре списания, баланс 0 ₽. Повтор оплаты не списал деньги дважды. У второго пользователя нет заказов и напоминаний, лимит 10 100 ₽.")
    return steps


def run_demo(database):
    from splitlab import timeline
    from splitlab.api import create_app

    clock = {}

    async def business_now(user_id, connection=None):
        return clock.get(user_id, START)

    with patch.object(timeline, "business_now", business_now):
        app = create_app(database, auth_secret_key=secrets.token_hex(32))
        with TestClient(app) as client:
            return replay(client, clock)


def render(steps):
    template = Path(__file__).with_name("sber_demo.html").read_text(encoding="utf-8")
    cards = []
    for i, step in enumerate(steps, start=1):
        date, title, value, detail = map(escape, step)
        previous = f'<a href="#step-{i-1}">Назад</a>' if i > 1 else "<span></span>"
        onward = (f'<a href="#step-{i+1}">Дальше →</a>' if i < len(steps)
                  else '<a href="#step-1">Сначала ↺</a>')
        cards.append(f"""<section id="step-{i}" tabindex="-1">
        <header><b>SplitLab</b><span>Учебная симуляция</span></header>
        <div><small>Шаг {i} из {len(steps)} · {date}</small>
        <h2>{title}</h2><strong>{value}</strong><p>{detail}</p></div>
        <footer><progress aria-label="Прогресс" max="{len(steps)}" value="{i}"></progress>
        <nav>{previous}{onward}</nav></footer></section>""")
    return template.replace("<!-- STEPS -->", "\n".join(cards))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html", type=Path, help="Write a new standalone walkthrough")
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        database = Path(folder) / "demo.sqlite3"
        # Importing splitlab.api also constructs its default application.
        # Point both instances at the temporary directory before importing it.
        env = {
            "SPLITLAB_DB_PATH": str(database), "SPLITLAB_ENV": "development",
            "GIGACHAT_CREDENTIALS": "", "TELEGRAM_BOT_TOKEN": "",
            "AUTH_TOKEN_TTL_MINUTES": "60", "WALLET_MAX_TOPUP_MINOR": "10000000",
        }
        with patch.dict(os.environ, env):
            steps = run_demo(database)
    print("SplitLab · учебная симуляция · синтетические данные")
    for date, title, value, detail in steps:
        print(f"\n{date}  {title} — {value}\n{detail}")
    if args.html:
        with args.html.open("x", encoding="utf-8") as output:
            output.write(render(steps))


if __name__ == "__main__":
    main()
