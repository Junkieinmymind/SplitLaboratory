"""Transparent, deterministic demo underwriting rules.

This is an educational heuristic, not a credit score or a real lending policy.
The language model never calculates or changes these numbers.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import ROUND_FLOOR, Decimal
from typing import Literal

History = Literal["on_time", "no_history", "late"]
MULTIPLIERS: dict[History, Decimal] = {
    "on_time": Decimal("1.00"),
    "no_history": Decimal("0.75"),
    "late": Decimal("0.40"),
}
MINIMUM_LIMIT = 1_000
MAXIMUM_LIMIT = 30_000
AFFORDABILITY_SHARE = Decimal("0.30")


@dataclass(frozen=True)
class RiskDecision:
    disposable_income: int
    baseline_limit: int
    history_multiplier: str
    approved_limit: int
    requested_amount: int
    approved: bool
    reason_code: str

    def to_dict(self) -> dict[str, int | str | bool]:
        return asdict(self)


def calculate_limit(
    income: int,
    monthly_expenses: int,
    existing_obligations: int,
    history: History,
    requested_amount: int,
) -> RiskDecision:
    """Calculate a demo spending limit using integer RUB and Decimal arithmetic."""
    values = (income, monthly_expenses, existing_obligations, requested_amount)
    if any(type(value) is not int or value < 0 for value in values):
        raise ValueError("All monetary values must be non-negative integers")
    if requested_amount == 0:
        raise ValueError("requested_amount must be greater than zero")
    if history not in MULTIPLIERS:
        raise ValueError(f"Unknown history status: {history}")

    disposable = max(income - monthly_expenses - existing_obligations, 0)
    baseline = min(
        int(
            (Decimal(disposable) * AFFORDABILITY_SHARE).to_integral_value(
                rounding=ROUND_FLOOR
            )
        ),
        MAXIMUM_LIMIT,
    )
    raw_limit = Decimal(baseline) * MULTIPLIERS[history]
    rounded_limit = int(
        (raw_limit / Decimal(100)).to_integral_value(rounding=ROUND_FLOOR)
    ) * 100

    if rounded_limit < MINIMUM_LIMIT:
        approved = False
        reason = "limit_below_minimum"
    elif requested_amount > rounded_limit:
        approved = False
        reason = "requested_amount_exceeds_limit"
    else:
        approved = True
        reason = "approved"

    return RiskDecision(
        disposable_income=disposable,
        baseline_limit=baseline,
        history_multiplier=str(MULTIPLIERS[history]),
        approved_limit=rounded_limit,
        requested_amount=requested_amount,
        approved=approved,
        reason_code=reason,
    )


MINIMUM_LIMIT_MINOR = 100_000
MAXIMUM_LIMIT_MINOR = 3_000_000
ROUNDING_UNIT_MINOR = 10_000


@dataclass(frozen=True)
class RiskDecisionMinor:
    """Risk result with every monetary field expressed in integer kopecks."""

    disposable_income_minor: int
    baseline_limit_minor: int
    history_multiplier: str
    approved_limit_minor: int
    requested_amount_minor: int
    approved: bool
    reason_code: str

    def to_dict(self) -> dict[str, int | str | bool]:
        return asdict(self)


def calculate_limit_minor(
    income_minor: int,
    monthly_expenses_minor: int,
    existing_obligations_minor: int,
    history: History,
    requested_amount_minor: int,
) -> RiskDecisionMinor:
    """Calculate a demo spending limit with integer kopecks and Decimal rules.

    This is the v1 money boundary. The original whole-RUB calculate_limit
    remains unchanged for the legacy API and frozen independent benchmark.
    """
    values = (
        income_minor,
        monthly_expenses_minor,
        existing_obligations_minor,
        requested_amount_minor,
    )
    if any(type(value) is not int or value < 0 for value in values):
        raise ValueError("All monetary values must be non-negative integer minor units")
    if requested_amount_minor == 0:
        raise ValueError("requested_amount_minor must be greater than zero")
    if history not in MULTIPLIERS:
        raise ValueError(f"Unknown history status: {history}")

    disposable = max(income_minor - monthly_expenses_minor - existing_obligations_minor, 0)
    baseline = min(
        int(
            (Decimal(disposable) * AFFORDABILITY_SHARE).to_integral_value(
                rounding=ROUND_FLOOR
            )
        ),
        MAXIMUM_LIMIT_MINOR,
    )
    raw_limit = Decimal(baseline) * MULTIPLIERS[history]
    rounded_limit = int(
        (raw_limit / Decimal(ROUNDING_UNIT_MINOR)).to_integral_value(
            rounding=ROUND_FLOOR
        )
    ) * ROUNDING_UNIT_MINOR

    if rounded_limit < MINIMUM_LIMIT_MINOR:
        approved = False
        reason = "limit_below_minimum"
    elif requested_amount_minor > rounded_limit:
        approved = False
        reason = "requested_amount_exceeds_limit"
    else:
        approved = True
        reason = "approved"

    return RiskDecisionMinor(
        disposable_income_minor=disposable,
        baseline_limit_minor=baseline,
        history_multiplier=str(MULTIPLIERS[history]),
        approved_limit_minor=rounded_limit,
        requested_amount_minor=requested_amount_minor,
        approved=approved,
        reason_code=reason,
    )
