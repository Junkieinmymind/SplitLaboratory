"""Evaluate frozen synthetic fixtures against actual Risk Engine outputs."""
from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from splitlab.risk import calculate_limit

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = (
    (ROOT / "data" / "demo_cases.csv", "monthly_expenses", "existing_obligations"),
    (ROOT / "data" / "demo_cases_boundary.csv", "expenses", "obligations"),
)


@dataclass
class Evaluation:
    total: int = 0
    exact_matches: int = 0
    reason_matches: int = 0
    tp: int = 0
    tn: int = 0
    fp: int = 0
    fn: int = 0
    mismatches: list[str] = field(default_factory=list)


def evaluate_fixture(path: Path, expenses_key: str, obligations_key: str) -> Evaluation:
    result = Evaluation()
    with path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    for row in rows:
        case_id = row.get("case_id", row.get("id", "unknown"))
        decision = calculate_limit(
            int(row["income"]), int(row[expenses_key]), int(row[obligations_key]),
            row["history"], int(row["requested_amount"]),
        )
        expected_limit = int(row["expected_limit"])
        expected_approved = row["expected_approved"].strip().lower() == "true"
        expected_reason = row.get("expected_reason")
        reason_matches = expected_reason is None or decision.reason_code == expected_reason
        result.total += 1
        result.reason_matches += int(reason_matches)
        exact = (
            decision.approved_limit == expected_limit
            and decision.approved == expected_approved
            and reason_matches
        )
        result.exact_matches += int(exact)
        if expected_approved and decision.approved:
            result.tp += 1
        elif not expected_approved and not decision.approved:
            result.tn += 1
        elif decision.approved:
            result.fp += 1
        else:
            result.fn += 1
        if not exact:
            result.mismatches.append(
                f"{case_id}: expected limit={expected_limit}, approved={expected_approved}, "
                f"reason={expected_reason}; actual limit={decision.approved_limit}, "
                f"approved={decision.approved}, reason={decision.reason_code}"
            )
    return result


def main() -> None:
    engine = hashlib.sha256((ROOT / "src/splitlab/risk.py").read_bytes()).hexdigest()
    print(f"Engine: splitlab.risk.calculate_limit sha256={engine}")
    print("Ruleset: educational-rub-v1 (data/RISK_REFERENCE.md)")
    total = Evaluation()
    evaluated_files = []
    for path, expenses_key, obligations_key in FIXTURES:
        result = evaluate_fixture(path, expenses_key, obligations_key)
        evaluated_files.append((path.name, result))
        total.total += result.total
        total.exact_matches += result.exact_matches
        total.reason_matches += result.reason_matches
        total.tp += result.tp
        total.tn += result.tn
        total.fp += result.fp
        total.fn += result.fn
        total.mismatches.extend(result.mismatches)
    for name, result in evaluated_files:
        ratio = result.exact_matches / result.total if result.total else 0
        print(f"{name}: {result.exact_matches}/{result.total} exact matches ({ratio:.1%})")
        print(
            f"{name} confusion matrix: TN={result.tn}, FP={result.fp}, "
            f"FN={result.fn}, TP={result.tp}"
        )
    ratio = total.exact_matches / total.total if total.total else 0
    print(f"TOTAL: {total.exact_matches}/{total.total} rule-conformance ({ratio:.1%})")
    print(
        f"Combined confusion matrix: TN={total.tn}, FP={total.fp}, "
        f"FN={total.fn}, TP={total.tp}"
    )
    print(f"Reason-code matches: {total.reason_matches}/{total.total}")
    if total.mismatches:
        print("MISMATCHES:")
        for mismatch in total.mismatches:
            print(f"- {mismatch}")
        raise SystemExit(1)
    print("All frozen fixtures match the deterministic educational rules.")
    print("This is rule-conformance, not predictive accuracy or fairness evidence.")


if __name__ == "__main__":
    main()
