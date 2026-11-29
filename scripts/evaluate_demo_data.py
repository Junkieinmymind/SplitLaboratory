"""Run the deterministic risk engine against the 50-case synthetic CSV."""
import csv
from pathlib import Path

from splitlab.risk import calculate_limit

ROOT = Path(__file__).resolve().parents[1]


def main():
    with (ROOT / "data" / "demo_cases.csv").open(
        encoding="utf-8", newline=""
    ) as file:
        rows = list(csv.DictReader(file))
    correct = 0
    for row in rows:
        result = calculate_limit(
            int(row["income"]),
            int(row["monthly_expenses"]),
            int(row["existing_obligations"]),
            row["history"],
            int(row["requested_amount"]),
        )
        correct += (
            result.approved_limit == int(row["expected_limit"])
            and str(result.approved).lower() == row["expected_approved"]
        )
    print(f"Checked {len(rows)} cases: {correct}/{len(rows)} exact matches")
    if correct != len(rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
