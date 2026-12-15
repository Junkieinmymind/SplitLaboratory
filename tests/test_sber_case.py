import csv
from pathlib import Path

import pytest

from splitlab.explanations import _single_sentence, template_explanation, template_explanation_minor
from splitlab.risk import calculate_limit, calculate_limit_minor


@pytest.mark.parametrize("filename,count", [("demo_cases.csv", 50), ("demo_cases_boundary.csv", 9)])
def test_frozen_verdicts_and_one_sentence(filename, count):
    with (Path(__file__).resolve().parents[1] / "data" / filename).open(encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    assert len(rows) == count
    for row in rows:
        income = int(row["income"])
        expenses = int(row.get("monthly_expenses") or row["expenses"])
        obligations = int(row.get("existing_obligations") or row["obligations"])
        amount = int(row["requested_amount"])
        legacy = calculate_limit(income, expenses, obligations, row["history"], amount)
        current = calculate_limit_minor(income * 100, expenses * 100, obligations * 100,
                                        row["history"], amount * 100)
        assert current.approved == legacy.approved == (row["expected_approved"].lower() == "true")
        assert current.approved_limit_minor == legacy.approved_limit * 100 == int(row["expected_limit"]) * 100
        assert current.reason_code == legacy.reason_code == row["expected_reason"]
        assert _single_sentence(template_explanation(legacy.to_dict()))
        assert _single_sentence(template_explanation_minor(current.to_dict()))


def test_explanation_shape():
    assert not _single_sentence("Одобрено. Ещё одно предложение.")
    assert not _single_sentence("")
    assert _single_sentence("Вам доступно 1000.20 ₽.")


def test_explanation_must_preserve_amounts_and_verdict():
    from splitlab.explanations import _matches_template

    template = template_explanation_minor(
        calculate_limit_minor(9000000, 3500000, 1000000, "no_history", 800000).to_dict()
    )
    assert _matches_template(template.replace(".", ",", 1), template)
    for wrong in (
        template.replace("одобрена", "отклонена"),
        template.replace("одобрена", "не одобрена"),
        template.replace("8000.00", "800000"),
        template.replace("8000.00", "10100.00").replace("доступно 10100.00", "доступно 8000.00"),
        "Покупка одобрена.",
    ):
        assert not _matches_template(wrong, template)
