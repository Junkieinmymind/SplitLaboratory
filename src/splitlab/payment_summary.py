"""Shared payment figures after refreshing the owner's schedule."""

from splitlab.models import Installment
from splitlab.money import format_money
from splitlab.pilot import percentage


async def payment_totals(owner):
    rows = await Installment.filter(plan__user_id=owner).exclude(plan__order__status="cancelled").values_list(
        "status", "amount_minor", "due_date"
    )
    open_rows = [(due, amount) for state, amount, due in rows if state in {"pending", "overdue"}]
    next_due = min((due for due, _ in open_rows), default=None)
    paid = [amount for state, amount, _ in rows if state in {"paid", "paid_late"}]
    late = sum(state == "paid_late" for state, _, _ in rows)
    return {
        "total": len(rows),
        "paid": len(paid),
        "paid_amount": format_money(sum(paid)),
        "paid_on_time": len(paid) - late,
        "on_time_percent": percentage(len(paid) - late, len(paid)),
        "paid_late": late,
        "overdue": sum(state == "overdue" for state, _, _ in rows),
        "outstanding": format_money(sum(amount for _, amount in open_rows)),
        "next_due": next_due,
        "next_total": format_money(sum(amount for due, amount in open_rows if due == next_due)),
    }
