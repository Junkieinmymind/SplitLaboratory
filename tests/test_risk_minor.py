"""Minor-unit Risk Engine tests for authenticated API v1."""

from __future__ import annotations

import pytest

from splitlab.risk import calculate_limit, calculate_limit_minor


def test_minor_formula_matches_approved_spec_example() -> None:
    result = calculate_limit_minor(
        income_minor=9_000_000,
        monthly_expenses_minor=3_500_000,
        existing_obligations_minor=1_000_000,
        history="no_history",
        requested_amount_minor=1_010_000,
    )
    assert result.disposable_income_minor == 4_500_000
    assert result.baseline_limit_minor == 1_350_000
    assert result.approved_limit_minor == 1_010_000
    assert result.approved is True
    assert result.reason_code == "approved"


def test_fractional_ruble_inputs_are_calculated_without_float() -> None:
    result = calculate_limit_minor(
        income_minor=9_000_050,
        monthly_expenses_minor=3_500_000,
        existing_obligations_minor=1_000_000,
        history="no_history",
        requested_amount_minor=1_010_000,
    )
    assert result.disposable_income_minor == 4_500_050
    assert result.baseline_limit_minor == 1_350_015
    # floor(1_350_015 * 0.75 / 10_000) * 10_000
    assert result.approved_limit_minor == 1_010_000
    assert result.approved is True


@pytest.mark.parametrize(
    ("history", "expected_limit"),
    [
        ("on_time", 1_350_000),
        ("no_history", 1_010_000),
        ("late", 540_000),
    ],
)
def test_minor_history_multipliers(history: str, expected_limit: int) -> None:
    result = calculate_limit_minor(
        income_minor=9_000_000,
        monthly_expenses_minor=3_500_000,
        existing_obligations_minor=1_000_000,
        history=history,  # type: ignore[arg-type]
        requested_amount_minor=1,
    )
    assert result.approved_limit_minor == expected_limit


def test_minor_cap_minimum_and_requested_amount_boundaries() -> None:
    capped = calculate_limit_minor(
        income_minor=100_000_000,
        monthly_expenses_minor=0,
        existing_obligations_minor=0,
        history="on_time",
        requested_amount_minor=3_000_000,
    )
    assert capped.baseline_limit_minor == 3_000_000
    assert capped.approved_limit_minor == 3_000_000
    assert capped.approved is True

    below_minimum = calculate_limit_minor(
        income_minor=100_000,
        monthly_expenses_minor=0,
        existing_obligations_minor=0,
        history="late",
        requested_amount_minor=1,
    )
    assert below_minimum.approved_limit_minor == 20_000
    assert below_minimum.approved is False
    assert below_minimum.reason_code == "limit_below_minimum"

    above_limit = calculate_limit_minor(
        income_minor=9_000_000,
        monthly_expenses_minor=3_500_000,
        existing_obligations_minor=1_000_000,
        history="on_time",
        requested_amount_minor=1_350_001,
    )
    assert above_limit.approved is False
    assert above_limit.reason_code == "requested_amount_exceeds_limit"


def test_minor_calculator_matches_legacy_ruble_calculator_for_whole_rubles() -> None:
    legacy = calculate_limit(90_000, 35_000, 10_000, "no_history", 10_000)
    minor = calculate_limit_minor(
        income_minor=9_000_000,
        monthly_expenses_minor=3_500_000,
        existing_obligations_minor=1_000_000,
        history="no_history",
        requested_amount_minor=1_000_000,
    )
    assert minor.disposable_income_minor == legacy.disposable_income * 100
    assert minor.baseline_limit_minor == legacy.baseline_limit * 100
    assert minor.approved_limit_minor == legacy.approved_limit * 100
    assert minor.approved is legacy.approved
    assert minor.reason_code == legacy.reason_code


@pytest.mark.parametrize("value", [True, -1, 1.5, "100"])
def test_minor_calculator_rejects_non_integer_or_negative_inputs(value) -> None:
    with pytest.raises(ValueError):
        calculate_limit_minor(
            income_minor=value,  # type: ignore[arg-type]
            monthly_expenses_minor=0,
            existing_obligations_minor=0,
            history="on_time",
            requested_amount_minor=1,
        )
