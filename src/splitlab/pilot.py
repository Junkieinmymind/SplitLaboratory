"""Aggregate actual recording days, independent of the educational business clock."""

from datetime import UTC, datetime, time, timedelta

from tortoise.transactions import in_transaction

from splitlab.models import Order, Payment, UnderwritingApplication, User


def percentage(numerator: int, denominator: int) -> int | None:
    """Nearest whole percent, with a missing value for an empty sample."""
    return (200 * numerator + denominator) // (2 * denominator) if denominator else None


async def pilot_report():
    today = datetime.now(UTC).date()
    first = today - timedelta(days=6)
    window = {
        "created_at__gte": datetime.combine(first, time.min, tzinfo=UTC),
        "created_at__lt": datetime.combine(today + timedelta(days=1), time.min, tzinfo=UTC),
    }
    days = {
        first + timedelta(days=i): {
            "registrations": 0, "applications": 0, "approved": 0, "rejected": 0,
            "orders": 0, "completed_orders": 0, "payments": 0, "paid_late": 0,
        }
        for i in range(7)
    }

    def increment(created, *fields):
        row = days[created.astimezone(UTC).date()]
        for field in fields:
            row[field] += 1

    async with in_transaction() as db:
        users = User.filter(role="user", **window).using_db(db)
        for created in await users.values_list("created_at", flat=True):
            increment(created, "registrations")
        applications = UnderwritingApplication.filter(user__role="user", **window).using_db(db)
        for created, status in await applications.values_list("created_at", "status"):
            increment(created, "applications", status)
        orders = Order.filter(user__role="user", **window).exclude(status="cancelled").using_db(db)
        for created, status in await orders.values_list("created_at", "status"):
            increment(created, "orders")
            if status == "completed":
                increment(created, "completed_orders")
        payments = Payment.filter(installment__plan__user__role="user", **window).exclude(
            installment__plan__order__status="cancelled"
        ).using_db(db)
        for created, state in await payments.values_list("created_at", "installment__status"):
            increment(created, "payments")
            if state == "paid_late":
                increment(created, "paid_late")

    totals = {key: sum(row[key] for row in days.values()) for key in days[first]}
    return {
        "from": first, "through": today, "timezone": "UTC",
        "days": [{"date": day, **row} for day, row in days.items()],
        "totals": totals,
        "approval_percent": percentage(totals["approved"], totals["applications"]),
        "completion_percent": percentage(totals["completed_orders"], totals["orders"]),
        "on_time_percent": percentage(totals["payments"] - totals["paid_late"], totals["payments"]),
    }
