"""Deterministic unit tests for the Reminder Agent.

All tests use synthetic facts, an injected clock and stubbed GigaChat callables.
No network access, credentials or live Telegram/GigaChat calls are involved.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from tortoise import Tortoise

from splitlab.bnpl import create_order_from_approved_application
from splitlab.config import Settings
from splitlab.db import build_tortoise_config
from splitlab.models import Installment, Product, Reminder, UnderwritingApplication, User
from splitlab.reminders import (
    TEXT_MODE_FALLBACK,
    TEXT_MODE_GIGACHAT,
    TEXT_MODE_NONE,
    TEXT_MODE_TEMPLATE,
    InstallmentFacts,
    ReminderPersistenceError,
    build_telegram_payload,
    build_template_text,
    format_amount_minor,
    format_date_ru,
    generate_reminder,
    persist_reminder,
    plan_reminder,
    reminder_key,
)

NOW = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
WINDOW_DAYS = 3
AMOUNT_MINOR = 249_875
DUE_DATE = date(2026, 12, 3)


def _facts(**overrides: object) -> InstallmentFacts:
    base: dict[str, object] = {
        "installment_id": "inst-1",
        "user_id": "demo-user",
        "due_date": DUE_DATE,
        "amount_minor": AMOUNT_MINOR,
        "status": "pending",
    }
    base.update(overrides)
    return InstallmentFacts(**base)  # type: ignore[arg-type]


def _template(kind: str = "upcoming") -> str:
    return build_template_text(kind, amount_minor=AMOUNT_MINOR, due_date=DUE_DATE)


def _plan(**overrides: object):
    channel = overrides.pop("channel", "inapp")
    return plan_reminder(
        _facts(**overrides),
        now=NOW,
        upcoming_window_days=WINDOW_DAYS,
        channel=channel,  # type: ignore[arg-type]
    )


# --- kind determination -------------------------------------------------------


def test_pending_inside_window_creates_upcoming():
    result = _plan()
    assert result.reminder is not None
    assert result.reminder.kind == "upcoming"
    assert result.reason == "upcoming"
    assert result.reminder.template_id == "reminder_upcoming_v1"
    assert result.text_mode == TEXT_MODE_TEMPLATE


def test_overdue_status_creates_overdue_regardless_of_due_date():
    # Backend status is the single source of truth for overdue; a future due_date
    # must not override it.
    result = _plan(status="overdue", due_date=date(2026, 12, 20))
    assert result.reminder is not None
    assert result.reminder.kind == "overdue"
    assert result.reminder.template_id == "reminder_overdue_v1"


def test_past_due_date_alone_does_not_become_overdue():
    result = _plan(status="pending", due_date=date(2026, 11, 1))
    assert result.reminder is None
    assert result.reason == "status_due_date_conflict"


def test_paid_status_skips_reminder():
    result = _plan(status="paid")
    assert result.reminder is None
    assert result.reason == "paid"
    assert result.text_mode == TEXT_MODE_NONE
    assert result.amount_minor == AMOUNT_MINOR
    assert result.source_status == "paid"


def test_paid_late_status_skips_reminder():
    result = _plan(status="paid_late")
    assert result.reminder is None
    assert result.reason == "paid_late"


def test_cancelled_status_skips_reminder():
    result = _plan(status="cancelled")
    assert result.reminder is None
    assert result.reason == "cancelled"


def test_unknown_status_skips_reminder_safely():
    result = _plan(status="refunded")
    assert result.reminder is None
    assert result.reason == "unknown_status"


# --- date boundaries ----------------------------------------------------------


def test_due_today_is_upcoming():
    result = _plan(due_date=NOW.date())
    assert result.reminder is not None
    assert result.reminder.kind == "upcoming"


def test_window_boundary_is_inclusive():
    on_edge = _plan(due_date=date(2026, 12, 4))  # 3 days ahead == window
    assert on_edge.reminder is not None
    assert on_edge.reminder.kind == "upcoming"

    past_edge = _plan(due_date=date(2026, 12, 5))  # 4 days ahead > window
    assert past_edge.reminder is None
    assert past_edge.reason == "outside_upcoming_window"


def test_date_after_window_is_skipped():
    result = _plan(due_date=date(2026, 12, 31))
    assert result.reminder is None
    assert result.reason == "outside_upcoming_window"


def test_scheduled_for_uses_injected_now_normalized_to_utc():
    result = plan_reminder(
        _facts(),
        now=datetime(2026, 12, 1, 9, 30),  # naive clock
        upcoming_window_days=WINDOW_DAYS,
        channel="inapp",
    )
    assert result.reminder is not None
    assert result.reminder.scheduled_for == datetime(2026, 12, 1, 9, 30, tzinfo=UTC)


# --- idempotency and channels -------------------------------------------------


def test_repeated_processing_has_stable_identity():
    first = _plan()
    second = _plan()
    assert first.identity == second.identity
    assert first.identity == ("inst-1", "upcoming", "inapp")
    assert first.reminder == second.reminder


def test_same_installment_in_two_channels_is_distinct():
    inapp = _plan(channel="inapp")
    telegram = _plan(channel="telegram")
    assert inapp.identity == ("inst-1", "upcoming", "inapp")
    assert telegram.identity == ("inst-1", "upcoming", "telegram")
    assert inapp.identity != telegram.identity


def test_reminder_key_matches_draft_identity():
    assert reminder_key("inst-9", "overdue", "telegram") == (
        "inst-9",
        "overdue",
        "telegram",
    )


# --- template and GigaChat fallback ------------------------------------------


def test_template_text_contains_amount_and_due_date():
    text = _template()
    assert "2 498,75 ₽" in text
    assert "03.12.2026" in text
    assert "2 498.75" not in text
    assert "2026-12-03" not in text


def test_amount_formatting_uses_minor_units():
    assert format_amount_minor(249_875) == "2 498,75 ₽"
    assert format_amount_minor(100_000) == "1 000,00 ₽"
    assert format_amount_minor(-50) == "-0,50 ₽"


def test_date_formatting_uses_day_month_year():
    assert format_date_ru(date(2026, 12, 3)) == "03.12.2026"
    assert format_date_ru(date(2026, 1, 31)) == "31.01.2026"
    overdue = build_template_text("overdue", amount_minor=249_875, due_date=DUE_DATE)
    assert "03.12.2026" in overdue and "2026-12-03" not in overdue


def test_template_fallback_without_gigachat_credentials(monkeypatch):
    monkeypatch.setattr(
        "splitlab.reminders.settings",
        SimpleNamespace(gigachat_credentials=None),
    )
    result = generate_reminder(
        _facts(),
        now=NOW,
        upcoming_window_days=WINDOW_DAYS,
        channel="inapp",
    )
    assert result.reminder is not None
    assert result.text_mode == TEXT_MODE_TEMPLATE
    assert result.reminder.message_text == _template()


def test_successful_mock_gigachat_rephrases_text():
    captured: dict[str, str] = {}

    def completion(prompt: str) -> str:
        captured["prompt"] = prompt
        return "Учебный платёж 2 498,75 ₽ нужно внести до 03.12.2026."

    result = generate_reminder(
        _facts(),
        now=NOW,
        upcoming_window_days=WINDOW_DAYS,
        channel="inapp",
        completion=completion,
    )
    assert result.text_mode == TEXT_MODE_GIGACHAT
    assert result.reminder is not None
    assert result.reminder.message_text.startswith("Учебный платёж")
    # The prompt must not leak identifiers or personal data and uses
    # human-readable amounts and dates.
    assert "inst-1" not in captured["prompt"]
    assert "demo-user" not in captured["prompt"]
    assert "2 498,75 ₽" in captured["prompt"]
    assert "03.12.2026" in captured["prompt"]


def test_empty_gigachat_response_falls_back_to_template():
    result = generate_reminder(
        _facts(),
        now=NOW,
        upcoming_window_days=WINDOW_DAYS,
        channel="inapp",
        completion=lambda prompt: "   ",
    )
    assert result.reminder is not None
    assert result.text_mode == TEXT_MODE_FALLBACK
    assert result.reminder.message_text == _template()


def test_gigachat_error_falls_back_to_template():
    def boom(prompt: str) -> str:
        raise RuntimeError("network unavailable")

    result = generate_reminder(
        _facts(),
        now=NOW,
        upcoming_window_days=WINDOW_DAYS,
        channel="inapp",
        completion=boom,
    )
    assert result.reminder is not None
    assert result.text_mode == TEXT_MODE_FALLBACK
    assert result.reminder.message_text == _template()


def test_unknown_numbers_in_rephrase_are_rejected():
    result = generate_reminder(
        _facts(),
        now=NOW,
        upcoming_window_days=WINDOW_DAYS,
        channel="inapp",
        completion=lambda prompt: "Платёж 100 000 ₽ просрочен уже 30 дней.",
    )
    assert result.reminder is not None
    assert result.text_mode == TEXT_MODE_FALLBACK
    assert result.reminder.message_text == _template()


def test_wrong_date_in_rephrase_is_rejected():
    result = generate_reminder(
        _facts(),
        now=NOW,
        upcoming_window_days=WINDOW_DAYS,
        channel="inapp",
        completion=lambda prompt: "Платёж 2 498.75 ₽ нужно внести до 2027-01-01.",
    )
    assert result.reminder is not None
    assert result.text_mode == TEXT_MODE_FALLBACK


def test_llm_cannot_change_amount_date_status_or_ids():
    facts = _facts(
        installment_id="inst-x",
        user_id="demo-7",
        amount_minor=123_456,
        due_date=date(2026, 12, 3),
        status="pending",
    )
    result = generate_reminder(
        facts,
        now=NOW,
        upcoming_window_days=WINDOW_DAYS,
        channel="telegram",
        completion=lambda prompt: "Учебный платёж 1 234,56 ₽ нужно внести до 03.12.2026.",
    )
    assert result.reminder is not None
    assert result.text_mode == TEXT_MODE_GIGACHAT
    assert result.reminder.installment_id == "inst-x"
    assert result.reminder.user_id == "demo-7"
    assert result.reminder.channel == "telegram"
    assert result.reminder.kind == "upcoming"
    assert result.amount_minor == 123_456
    assert result.due_date == date(2026, 12, 3)
    assert result.source_status == "pending"


# --- input validation ---------------------------------------------------------


def test_invalid_channel_is_rejected():
    with pytest.raises(ValueError):
        plan_reminder(_facts(), now=NOW, upcoming_window_days=WINDOW_DAYS, channel="sms")


def test_negative_window_is_rejected():
    with pytest.raises(ValueError):
        plan_reminder(_facts(), now=NOW, upcoming_window_days=-1, channel="inapp")


def test_non_positive_amount_is_rejected():
    with pytest.raises(ValueError):
        _plan(amount_minor=0)


def test_boolean_amount_is_rejected():
    with pytest.raises(ValueError):
        _plan(amount_minor=True)


def test_empty_installment_id_is_rejected():
    with pytest.raises(ValueError):
        _plan(installment_id="  ")


def test_naive_clock_is_treated_as_utc():
    result = plan_reminder(
        _facts(),
        now=datetime(2026, 12, 1, 12, 0),
        upcoming_window_days=WINDOW_DAYS,
        channel="inapp",
    )
    assert result.reminder is not None
    assert result.reminder.scheduled_for.tzinfo == UTC



# --- persistence ----------------------------------------------------------------


def test_reminder_persistence_is_owner_scoped_idempotent_and_rechecks_facts(tmp_path):
    async def scenario() -> None:
        await Tortoise.init(
            config=build_tortoise_config(tmp_path / "reminders.sqlite3")
        )
        await Tortoise.generate_schemas(safe=True)
        try:
            owner_id = str(uuid4())
            other_id = str(uuid4())
            await User.create(
                user_id=owner_id,
                username="reminder-owner",
                password_hash="test-only-not-a-real-password-hash",
                role="user",
            )
            await User.create(
                user_id=other_id,
                username="reminder-other",
                password_hash="test-only-not-a-real-password-hash",
                role="user",
            )
            product = await Product.create(
                product_id="reminder-product",
                name="Synthetic reminder test product",
                description="Not a real purchase",
                category="demo",
                price_minor=999_501,
                is_active=True,
            )
            application = await UnderwritingApplication.create(
                application_id=str(uuid4()),
                user_id=owner_id,
                product_id=product.product_id,
                price_minor=999_501,
                status="approved",
            )
            order = await create_order_from_approved_application(
                application.application_id, date(2026, 12, 3)
            )
            parts = order["installments"]
            first = parts[0]

            facts = InstallmentFacts(
                installment_id=first["installment_id"],
                user_id=owner_id,
                due_date=date.fromisoformat(first["due_date"]),
                amount_minor=first["amount_minor"],
                status=first["status"],
            )
            planned = plan_reminder(
                facts,
                now=NOW,
                upcoming_window_days=5,
                channel="inapp",
            )
            created = await persist_reminder(planned)
            assert created["already_exists"] is False
            assert created["status"] == "pending"
            assert created["kind"] == "upcoming"
            assert created["user_id"] == owner_id
            assert await Reminder.all().count() == 1

            retried = await persist_reminder(planned)
            assert retried["already_exists"] is True
            assert retried["reminder_id"] == created["reminder_id"]
            assert await Reminder.all().count() == 1

            # Same installment and kind may have an independent Telegram
            # reminder; uniqueness is scoped to the delivery channel.
            telegram_plan = plan_reminder(
                facts,
                now=NOW,
                upcoming_window_days=5,
                channel="telegram",
            )
            telegram_saved = await persist_reminder(telegram_plan)
            assert telegram_saved["already_exists"] is False
            assert await Reminder.all().count() == 2

            # A caller cannot persist a reminder for a different user, even
            # when the installment ID is known.
            second = parts[1]
            foreign_facts = InstallmentFacts(
                installment_id=second["installment_id"],
                user_id=other_id,
                due_date=date.fromisoformat(second["due_date"]),
                amount_minor=second["amount_minor"],
                status=second["status"],
            )
            foreign_plan = plan_reminder(
                foreign_facts,
                now=NOW,
                upcoming_window_days=14,
                channel="inapp",
            )
            with pytest.raises(ReminderPersistenceError) as foreign:
                await persist_reminder(foreign_plan)
            assert foreign.value.code == "REMINDER_OWNER_MISMATCH"

            # A planned payload cannot be persisted after the backend state
            # changes. The service never turns an outdated pending reminder
            # into an overdue one itself.
            third = parts[2]
            stale_facts = InstallmentFacts(
                installment_id=third["installment_id"],
                user_id=owner_id,
                due_date=date.fromisoformat(third["due_date"]),
                amount_minor=third["amount_minor"],
                status=third["status"],
            )
            stale_plan = plan_reminder(
                stale_facts,
                now=NOW,
                upcoming_window_days=30,
                channel="inapp",
            )
            await Installment.filter(
                installment_id=third["installment_id"]
            ).update(status="overdue")
            with pytest.raises(ReminderPersistenceError) as stale:
                await persist_reminder(stale_plan)
            assert stale.value.code == "REMINDER_FACTS_STALE"
            assert await Reminder.all().count() == 2
        finally:
            await Tortoise.close_connections()

    asyncio.run(scenario())


@pytest.mark.parametrize("reply", [
    "Платёж 498.75 ₽ нужно внести до 2026-12-03.",
    "Платёж 2 498.75 ₽ нужно внести до 2026-03-12.",
    "Платёж 2 498.75 ₽ просрочен с 2026-12-03.",
    "Платёж уже погашен.",
    "Платёж 2 498.75 ₽ до 2026-12-03, штраф 2 ₽.",
    "Платёж -2 498.75 ₽ до 2026-12-03.",
    12,
])
def test_incomplete_or_rearranged_reminder_facts_fall_back(reply):
    result = generate_reminder(_facts(), now=NOW, upcoming_window_days=WINDOW_DAYS,
                               channel="inapp", completion=lambda _: reply)
    assert result.text_mode == TEXT_MODE_FALLBACK
    assert result.reminder.message_text == _template()


def test_window_configuration(monkeypatch):
    key = "REMINDER_UPCOMING_WINDOW_DAYS"
    monkeypatch.delenv(key, raising=False)
    assert Settings.from_env().reminder_upcoming_window_days == 2
    monkeypatch.setenv(key, "5")
    assert Settings.from_env().reminder_upcoming_window_days == 5


@pytest.mark.parametrize("value", ["0", "-1", "", "2.5", "true", "1_0", " 3"])
def test_invalid_window_configuration(monkeypatch, value):
    monkeypatch.setenv("REMINDER_UPCOMING_WINDOW_DAYS", value)
    with pytest.raises(ValueError, match="REMINDER_UPCOMING_WINDOW_DAYS"):
        Settings.from_env()


@pytest.mark.parametrize("identifier", [None, "r-1"])
def test_telegram_payload_is_an_explicit_allowlist(identifier):
    draft = _plan(channel="telegram").reminder
    assert draft is not None
    draft = replace(draft, scheduled_for=NOW.astimezone(timezone(timedelta(hours=5))))
    payload = build_telegram_payload(draft, reminder_id=identifier)
    expected = {
        "installment_id": "inst-1",
        "kind": "upcoming",
        "channel": "telegram",
        "scheduled_for": NOW.isoformat(),
        "message_text": draft.message_text,
        "template_id": draft.template_id,
    }
    if identifier is not None:
        expected["reminder_id"] = identifier
    assert json.loads(json.dumps(payload)) == expected
    assert draft.user_id not in json.dumps(payload)


def test_telegram_payload_rejects_inapp():
    draft = _plan().reminder
    assert draft is not None
    with pytest.raises(ValueError, match="telegram"):
        build_telegram_payload(draft)
