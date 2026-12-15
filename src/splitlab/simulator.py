"""Pure payment-schedule simulator. It does not move money or charge fees."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any


def split_into_four(amount: int) -> list[int]:
    """Split an integer RUB amount into four parts, placing remainder in the last week."""
    if type(amount) is not int or amount < 4:
        raise ValueError("amount must be at least four whole rubles")
    base, remainder = divmod(amount, 4)
    return [base, base, base, base + remainder]


def simulate_schedule(
    purchase_amount: int,
    first_payment_date: date,
    late_days: list[int] | None = None,
) -> dict[str, Any]:
    """Create four weekly installments with optional hypothetical payment delays."""
    if type(purchase_amount) is not int or purchase_amount < 4:
        raise ValueError("purchase_amount must be at least four whole rubles")
    delays = late_days if late_days is not None else [0, 0, 0, 0]
    if len(delays) != 4 or any(
        type(day) is not int or day < 0 or day > 90 for day in delays
    ):
        raise ValueError("late_days must contain four integers between 0 and 90")

    amounts = split_into_four(purchase_amount)
    installments = []
    for index, (amount, delay) in enumerate(zip(amounts, delays, strict=True), start=1):
        due = first_payment_date + timedelta(days=7 * (index - 1))
        paid = due + timedelta(days=delay)
        installments.append(
            {
                "number": index,
                "amount": amount,
                "due_date": due.isoformat(),
                "paid_date": paid.isoformat(),
                "delay_days": delay,
                "status": "on_time" if delay == 0 else "late",
            }
        )

    return {
        "purchase_amount": purchase_amount,
        "installment_count": 4,
        "total_scheduled": sum(item["amount"] for item in installments),
        "on_time_count": sum(item["status"] == "on_time" for item in installments),
        "late_count": sum(item["status"] == "late" for item in installments),
        "installments": installments,
        "disclaimer": "Учебная симуляция: реальные платежи и штрафы не выполняются.",
    }
