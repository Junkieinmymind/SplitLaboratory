"""Generate 50 deterministic regression fixtures from the current risk engine."""
import csv
from pathlib import Path

from splitlab.risk import calculate_limit

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "demo_cases.csv"
HISTORIES = ("on_time", "no_history", "late")


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "case_id",
        "income",
        "monthly_expenses",
        "existing_obligations",
        "history",
        "requested_amount",
        "expected_limit",
        "expected_approved",
    ]
    with OUT.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for index in range(50):
            income = 45_000 + ((index * 7_919) % 140_000)
            expenses = 10_000 + ((index * 3_571) % 50_000)
            obligations = (index * 1_879) % 25_000
            history = HISTORIES[index % 3]
            requested = 1_000 + ((index * 3_000) % 35_000)
            result = calculate_limit(
                income, expenses, obligations, history, requested
            )
            writer.writerow(
                {
                    "case_id": f"S{index + 1:03d}",
                    "income": income,
                    "monthly_expenses": expenses,
                    "existing_obligations": obligations,
                    "history": history,
                    "requested_amount": requested,
                    "expected_limit": result.approved_limit,
                    "expected_approved": str(result.approved).lower(),
                }
            )
    print(f"Generated 50 self-consistency regression fixtures: {OUT}")


if __name__ == "__main__":
    main()
