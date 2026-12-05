"""Deterministic unit tests for the Reminder Agent.

All tests use synthetic facts, an injected clock and stubbed GigaChat callables.
No network access, credentials or live Telegram/GigaChat calls are involved.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from splitlab.reminders import (
    TEXT_MODE_FALLBACK,
    TEXT_MODE_GIGACHAT,
    TEXT_MODE_NONE,
    TEXT_MODE_TEMPLATE,
    InstallmentFacts,
    build_template_text,
    format_amount_minor,
    generate_reminder,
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
    assert "2 498.75 ₽" in text
    assert "2026-12-03" in text


def test_amount_formatting_uses_minor_units():
    assert format_amount_minor(249_875) == "2 498.75 ₽"
    assert format_amount_minor(100_000) == "1 000.00 ₽"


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
        return "Учебный платёж 2 498.75 ₽ нужно внести до 2026-12-03."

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
    # The prompt must not leak identifiers or personal data.
    assert "inst-1" not in captured["prompt"]
    assert "demo-user" not in captured["prompt"]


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
        completion=lambda prompt: "Учебный платёж 1 234.56 ₽ нужно внести до 03.12.2026.",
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
