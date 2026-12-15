from datetime import date

import pytest

from splitlab.simulator import simulate_schedule, split_into_four


def test_four_installments_sum_to_purchase_amount():
    parts = split_into_four(10_001)
    assert parts == [2_500, 2_500, 2_500, 2_501]
    assert sum(parts) == 10_001


def test_schedule_is_weekly_and_marks_delays():
    result = simulate_schedule(12_000, date(2026, 12, 1), [0, 2, 0, 7])
    items = result["installments"]
    assert [item["amount"] for item in items] == [3_000] * 4
    assert [item["due_date"] for item in items] == [
        "2026-12-01",
        "2026-12-08",
        "2026-12-15",
        "2026-12-22",
    ]
    assert [item["status"] for item in items] == ["on_time", "late", "on_time", "late"]
    assert result["late_count"] == 2


@pytest.mark.parametrize("amount", [1, 2, 3])
def test_no_zero_installments(amount):
    with pytest.raises(ValueError):
        simulate_schedule(amount, date.today())
    with pytest.raises(ValueError):
        split_into_four(amount)
    assert split_into_four(4) == [1, 1, 1, 1]


def test_invalid_delay_list_is_rejected():
    with pytest.raises(ValueError):
        simulate_schedule(1_000, date.today(), [0, 0])


def test_non_positive_amount_is_rejected():
    with pytest.raises(ValueError):
        split_into_four(0)
 
def test_boolean_values_are_rejected():
    with pytest.raises(ValueError):
        split_into_four(True)

    with pytest.raises(ValueError):
        simulate_schedule(1_000, date(2026, 12, 1), [0, 0, True, 0])
