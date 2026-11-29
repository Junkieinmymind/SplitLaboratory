"""Pure payment-schedule simulator. It does not move money or charge fees."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any


def split_into_four(amount: int) -> list[int]:
    """Split an integer RUB amount evenly, distributing remainder to early weeks."""
    if not isinstance(amount, int) or amount <= 0:
        raise ValueError("amount must be a positive integer")
    base, remainder = divmod(amount, 4)
    return [base + (1 if week < remainder else 0) for week in range(4)]


def simulate_schedule(
    purchase_amount: int,
    first_payment_date: date,
    late_days: list[int] | None = None,
) -> dict[str, Any]:
    """Create four weekly installments with optional hypothetical payment delays."""
    if not isinstance(purchase_amount, int) or purchase_amount <= 0:
        raise ValueError("purchase_amount must be a positive integer")
    delays = late_days if late_days is not None else [0, 0, 0, 0]
    if len(delays) != 4 or any(
        not isinstance(day, int) or day < 0 or day > 90 for day in delays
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
