"""Synchronise one owner's due dates and in-app reminders."""

from datetime import UTC, datetime, time, timedelta
from uuid import uuid4

from tortoise import connections
from tortoise.expressions import Q
from tortoise.transactions import in_transaction

from splitlab.config import settings
from splitlab.models import Installment, PersonalClock, Reminder
from splitlab.reminders import InstallmentFacts, plan_reminder


async def clock_available(connection=None) -> bool:
    """Unextended SQLite v1 stays usable until its offline upgrade."""
    db = connection if connection is not None else connections.get("default")
    _, rows = await db.execute_query(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='personal_clocks_v1'"
    )
    return bool(rows)


async def business_now(user_id: str, connection=None) -> datetime:
    """Read the owner's calendar without opting them in or changing system time."""
    if await clock_available(connection):
        query = PersonalClock.filter(user_id=user_id)
        if connection is not None:
            query = query.using_db(connection)
        clock = await query.first()
        if clock is not None:
            return datetime.combine(clock.today, time.min, tzinfo=UTC)
    return datetime.now(UTC)


async def close_alerts(installment_id, connection, *, kind=None):
    query = Reminder.filter(installment_id=installment_id, status="pending")
    if kind:
        query = query.filter(kind=kind)
    await query.using_db(connection).update(status="cancelled", updated_at=datetime.now(UTC))


async def sync_schedule(
    user_id: str, connection, *, now=None, upcoming_window_days: int | None = None
):
    """Run inside the transaction that changes the schedule."""
    moment = now or await business_now(user_id, connection)
    window = (
        settings.reminder_upcoming_window_days
        if upcoming_window_days is None else upcoming_window_days
    )
    if type(window) is not int or window <= 0:
        raise ValueError("upcoming_window_days must be a positive integer")
    # Keep even very large positive windows within the supported calendar.
    remaining = (datetime.max.date() - moment.date()).days
    cutoff = moment.date() + timedelta(days=min(window, remaining))
    await Reminder.filter(
        user_id=user_id, status="pending", installment__plan__order__status="cancelled"
    ).using_db(connection).update(status="cancelled", updated_at=datetime.now(UTC))
    due = await Installment.filter(
        Q(status="overdue") | Q(status="pending", due_date__lte=cutoff),
        plan__user_id=user_id, plan__order__status="active",
    ).using_db(connection)
    if not due:
        return
    rows = await Reminder.filter(
        user_id=user_id, channel="inapp", installment_id__in=[i.installment_id for i in due]
    ).using_db(connection)
    existing = {(row.installment_id, row.kind): row for row in rows}
    for item in due:
        if item.status == "pending" and item.due_date < moment.date():
            item.status = "overdue"
            item.version += 1
            await item.save(using_db=connection, update_fields=["status", "version", "updated_at"])
            await close_alerts(item.installment_id, connection, kind="upcoming")
        draft = plan_reminder(
            InstallmentFacts(item.installment_id, user_id, item.due_date, item.amount_minor, item.status),
            now=moment, upcoming_window_days=window, channel="inapp",
        ).reminder
        if draft is None:
            continue
        current = existing.get((item.installment_id, draft.kind))
        if current is not None:
            # A rescheduled installment can become due again after its earlier
            # reminder was cancelled. The unique (installment, kind, channel)
            # key prevents a second row, so refresh that one instead.
            if current.status == "cancelled":
                await Reminder.filter(reminder_id=current.reminder_id).using_db(
                    connection
                ).update(
                    status="pending",
                    scheduled_for=draft.scheduled_for,
                    message_text=draft.message_text,
                    template_id=draft.template_id,
                    sent_at=None,
                    version=current.version + 1,
                    updated_at=datetime.now(UTC),
                )
            continue
        await Reminder.create(
            reminder_id=str(uuid4()), user_id=user_id, installment_id=item.installment_id,
            kind=draft.kind, channel=draft.channel, scheduled_for=draft.scheduled_for,
            status="pending", message_text=draft.message_text, template_id=draft.template_id,
            using_db=connection,
        )


async def refresh_schedule(user_id):
    async with in_transaction() as connection:
        await sync_schedule(user_id, connection)
