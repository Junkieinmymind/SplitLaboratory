"""Generate candidate inputs only; never generate or overwrite expected labels."""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HISTORIES = ("on_time", "no_history", "late")
FIELDS = ("case_id", "income", "monthly_expenses", "existing_obligations", "history", "requested_amount")


def generate_rows() -> list[dict[str, int | str]]:
    """Create deterministic input-only rows with no reference to the Risk Engine."""
    return [
        {
            "case_id": f"G{i + 1:03d}",
            "income": 45_000 + ((i * 7_919) % 140_000),
            "monthly_expenses": 10_000 + ((i * 3_571) % 50_000),
            "existing_obligations": (i * 1_879) % 25_000,
            "history": HISTORIES[i % len(HISTORIES)],
            "requested_amount": 1_000 + ((i * 3_000) % 35_000),
        }
        for i in range(50)
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "demo_cases.generated.csv")
    args = parser.parse_args()
    output = args.output if args.output.is_absolute() else ROOT / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(generate_rows())
    print(f"Generated {len(generate_rows())} input-only rows: {output}")
    print("Frozen benchmark fixtures were not modified and no expected labels were generated.")


if __name__ == "__main__":
    main()
