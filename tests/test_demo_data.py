import csv
from pathlib import Path

from splitlab.risk import calculate_limit


def test_all_fifty_synthetic_cases_match_the_risk_engine():
    path = Path(__file__).resolve().parents[1] / "data" / "demo_cases.csv"
    with path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))

    assert len(rows) == 50
    for row in rows:
        result = calculate_limit(
            int(row["income"]),
            int(row["monthly_expenses"]),
            int(row["existing_obligations"]),
            row["history"],
            int(row["requested_amount"]),
        )
        assert result.approved_limit == int(row["expected_limit"]), row["case_id"]
        assert str(result.approved).lower() == row["expected_approved"], row["case_id"]
