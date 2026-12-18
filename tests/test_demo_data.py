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
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            assert node.attr != "calculate_limit"
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            assert all(alias.name.split(".")[-1] != "calculate_limit" for alias in node.names)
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
    assert "Engine: splitlab.risk.calculate_limit sha256=" in output
    assert "Ruleset: educational-rub-v1" in output
    assert "50/50" in output
    assert "9/9" in output
    assert "59/59 rule-conformance" in output
    assert "demo_cases.csv confusion matrix: TN=33, FP=0, FN=0, TP=17" in output
    assert "Combined confusion matrix: TN=37, FP=0, FN=0, TP=22" in output


def test_frozen_labels_against_independent_integer_reference():
    # Keep this reference independent of risk.py constants, arithmetic and generator.
    weights = {"on_time": 100, "no_history": 75, "late": 40}
    seen = set()
    for name, expense, debt in [
        ("demo_cases.csv", "monthly_expenses", "existing_obligations"),
        ("demo_cases_boundary.csv", "expenses", "obligations"),
    ]:
        with (ROOT / "data" / name).open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream):
                key = row.get("case_id") or row["id"]
                assert key not in seen
                seen.add(key)
                free = int(row["income"]) - int(row[expense]) - int(row[debt])
                base = min(max(free, 0) * 3 // 10, 30_000)
                limit = base * weights[row["history"]] // 10_000 * 100
                if limit < 1_000:
                    reason = "limit_below_minimum"
                elif int(row["requested_amount"]) > limit:
                    reason = "requested_amount_exceeds_limit"
                else:
                    reason = "approved"
                assert int(row["expected_limit"]) == limit, key
                assert row["expected_reason"] == reason, key
                assert row["expected_approved"].lower() == str(reason == "approved").lower(), key
    assert len(seen) == 59


def test_zero_disposable_income():
    result = calculate_limit(50_000, 40_000, 10_000, "on_time", 1_000)
    assert result.approved_limit == 0
    assert not result.approved
    assert result.reason_code == "limit_below_minimum"
