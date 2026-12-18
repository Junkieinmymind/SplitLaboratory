"""Human-readable decision explanations with an optional GigaChat adapter."""

from __future__ import annotations

import asyncio
import logging
import re

from splitlab.config import settings
from splitlab.gigachat_client import complete


def _single_sentence(text: str) -> bool:
    # Ignore decimal separators in displayed amounts.
    normalized = re.sub(r"(?<=\d)\.(?=\d)", ",", text.strip())
    return bool(re.fullmatch(r"[^.!?\n]{1,220}[.!?]?", normalized))


def template_explanation(decision: dict[str, int | str | bool]) -> str:
    limit = int(decision["approved_limit"])
    requested = int(decision["requested_amount"])
    disposable = int(decision["disposable_income"])
    return _reason(decision, *(f"{v:,}".replace(",", " ") for v in (limit, requested, disposable)))


def _reason(decision, limit, requested, disposable):
    if decision["approved"]:
        return (
            f"Покупка на {requested} ₽ одобрена, потому что при остатке {disposable} ₽ "
            f"после расходов вам доступно {limit} ₽ с учётом истории платежей."
        )
    if decision["reason_code"] == "limit_below_minimum":
        return (
            f"После расходов и с учётом истории платежей доступно {limit} ₽, "
            "а для покупки частями нужно хотя бы 1 000 ₽."
        )
    return (
        f"Покупка на {requested} ₽ отклонена, потому что после расходов "
        f"и с учётом истории платежей доступно только {limit} ₽."
    )


def _matches_template(text: str, template: str) -> bool:
    """Check observable amounts and verdict markers before displaying model text."""
    if not isinstance(text, str) or not _single_sentence(text):
        return False

    def numbers(value):
        return re.findall(r"\d+(?:[.,]\d+)?", re.sub(r"(?<=\d)[ \xa0\u202f](?=\d)", "", value).replace(",", "."))

    if numbers(text) != numbers(template) or text.count("₽") != template.count("₽"):
        return False
    words = text.casefold().replace("ё", "е")
    if re.search(r"[^а-я0-9 .,!?₽:;()—–«»\xa0\u202f]", words):
        return False
    if re.search(r"\b(?:не|нет|отказ|запрещено|обещаем|переведи|оплати|срочно)\b", words):
        return False
    if re.search(r"кредит|гарант|штраф|[+−-]\s*\d|не\s+(одобрен|отклонен)", words):
        return False
    for marker in ("одобрена", "отклонена", "хотя бы"):
        if (marker in words) != (marker in template.casefold()):
            return False
    return True


def _explain(template: str) -> tuple[str, str]:
    if not settings.gigachat_credentials:
        return template, "template"
    try:
        prompt = (
            "Перефразируй учебное объяснение SplitLab одним простым предложением. "
            "Сохрани все суммы в рублях со знаком ₽ в исходном порядке, слова "
            "«одобрена», «отклонена» или «хотя бы», если они есть в тексте. "
            "Не добавляй других чисел, обещаний или советов. Исходный текст:\n"
            + template
        )
        text = complete(prompt, settings)
        if not isinstance(text, str):
            logging.getLogger(__name__).warning("GigaChat fallback: unavailable text")
            return template, "template_fallback"
        text = text.strip()
        if _matches_template(text, template):
            return text, "gigachat"
        logging.getLogger(__name__).warning("GigaChat fallback: rejected wording or amounts")
    except Exception:
        # Keep the application available during SDK or network failures.
        pass
    return template, "template_fallback"


def explain_decision(decision: dict[str, int | str | bool]) -> tuple[str, str]:
    return _explain(template_explanation(decision))


def template_explanation_minor(decision: dict[str, int | str | bool]) -> str:
    """Render a one-sentence explanation from the minor-unit Risk Engine result."""
    from splitlab.money import format_money

    limit = format_money(int(decision["approved_limit_minor"]))
    requested = format_money(int(decision["requested_amount_minor"]))
    disposable = format_money(int(decision["disposable_income_minor"]))

    return _reason(decision, limit, requested, disposable)


def explain_decision_minor(
    decision: dict[str, int | str | bool],
) -> tuple[str, str]:
    """Explain a minor-unit result; the model cannot alter any decision facts."""
    return _explain(template_explanation_minor(decision))


async def explain_async(decision, *, timeout=4.0):
    """Bound the caller's wait even if OAuth and completion each need a timeout."""
    template = template_explanation_minor(decision)
    if not settings.gigachat_credentials:
        return template, "template"
    try:
        async with asyncio.timeout(timeout):
            return await asyncio.to_thread(_explain, template)
    except TimeoutError:
        logging.getLogger(__name__).warning("GigaChat fallback: deadline exceeded")
        return template, "template_fallback"
