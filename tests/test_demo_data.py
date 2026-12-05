import ast
import csv
import subprocess
import sys
from pathlib import Path

from splitlab.risk import calculate_limit

ROOT = Path(__file__).resolve().parents[1]


def _check_fixture(path: Path, expenses_key: str, obligations_key: str) -> int:
    with path.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    assert rows, f"{path.name} must not be empty"
    for row in rows:
        result = calculate_limit(
            int(row["income"]), int(row[expenses_key]), int(row[obligations_key]),
            row["history"], int(row["requested_amount"]),
        )
        case_id = row.get("case_id", row.get("id"))
        assert result.approved_limit == int(row["expected_limit"]), case_id
        assert result.approved is (row["expected_approved"].lower() == "true"), case_id
        if row.get("expected_reason"):
            assert result.reason_code == row["expected_reason"], case_id
    return len(rows)


def test_fifty_frozen_synthetic_cases_match_risk_engine():
    assert _check_fixture(
        ROOT / "data" / "demo_cases.csv", "monthly_expenses", "existing_obligations"
    ) == 50


def test_nine_frozen_boundary_cases_match_risk_engine():
    assert _check_fixture(
        ROOT / "data" / "demo_cases_boundary.csv", "expenses", "obligations"
    ) == 9


def test_input_generator_never_generates_expected_labels():
    source = (ROOT / "scripts" / "generate_demo_data.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported_modules = {
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
    }
    identifiers = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    assert "splitlab.risk" not in imported_modules
    assert "calculate_limit" not in identifiers
    assert "expected_limit" not in source
    assert "expected_approved" not in source


def test_evaluator_reports_all_frozen_cases_without_mismatch(capsys):
    completed = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "evaluate_demo_data.py")],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    output = completed.stdout
    assert "50/50" in output
    assert "9/9" in output
    assert "59/59 rule-conformance" in output
    assert "demo_cases.csv confusion matrix: TN=33, FP=0, FN=0, TP=17" in output
    assert "Combined confusion matrix: TN=37, FP=0, FN=0, TP=22" in output
