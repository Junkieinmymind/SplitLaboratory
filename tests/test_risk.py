import pytest

from splitlab.risk import calculate_limit


def test_no_history_example_rounds_down_to_hundred():
    result = calculate_limit(90_000, 35_000, 10_000, "no_history", 10_000)
    assert result.disposable_income == 45_000
    assert result.baseline_limit == 13_500
    assert result.approved_limit == 10_100
    assert result.approved is True


def test_history_multipliers_are_applied():
    on_time = calculate_limit(90_000, 35_000, 10_000, "on_time", 12_000)
    late = calculate_limit(90_000, 35_000, 10_000, "late", 5_000)
    assert on_time.approved_limit == 13_500
    assert late.approved_limit == 5_400


def test_expenses_cannot_create_negative_disposable_income():
    result = calculate_limit(20_000, 25_000, 1_000, "on_time", 1_000)
    assert result.disposable_income == 0
    assert result.approved_limit == 0
    assert result.reason_code == "limit_below_minimum"


def test_requested_amount_above_limit_is_declined():
    result = calculate_limit(90_000, 35_000, 10_000, "on_time", 20_000)
    assert result.approved is False
    assert result.reason_code == "requested_amount_exceeds_limit"


@pytest.mark.parametrize("value", [-1, -100])
def test_negative_values_are_rejected(value):
    with pytest.raises(ValueError):
        calculate_limit(90_000, value, 0, "on_time", 1_000)
 
def test_boolean_money_values_are_rejected():
    with pytest.raises(ValueError):
        calculate_limit(True, 35_000, 10_000, "on_time", 1_000)
