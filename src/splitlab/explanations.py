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


_MONEY = re.compile(
    r"(?<![\w.,])([0-9]{1,3}(?:[ \xa0\u202f][0-9]{3})+|[0-9]+)"
    r"(?:[.,]([0-9]{1,2}))?[ \xa0\u202f]*(?:₽|руб(?:ль|ля|лей)?\b)",
    re.IGNORECASE,
)


def _amounts(text: str) -> list[int] | None:
    """Compare exact kopecks, requiring a currency for every amount."""
    amounts = []

    def collect(match):
        rubles = int("".join(match[1].split()))
        kopecks = int((match[2] or "").ljust(2, "0"))
        amounts.append(rubles * 100 + kopecks)
        return " "

    remaining = _MONEY.sub(collect, text)
    if re.search(r"\d|₽|\bруб(?:ль|ля|лей)?\b", remaining, re.IGNORECASE):
        return None
    return amounts


def _rejection(text: str, template: str) -> str | None:
    if not isinstance(text, str) or not _single_sentence(text):
        return "sentence"
    expected = _amounts(template)
    if not expected or _amounts(text) != expected:
        return "amounts"
    words = text.casefold().replace("ё", "е")
    if re.search(r"[^а-я0-9 .,!?₽:;()—–«»\xa0\u202f]", words):
        return "characters"
    if re.search(r"\b(?:не|нет|отказ\w*|запрещено|обещаем|переведи|оплати|срочно)\b", words):
        return "unsafe wording"
    if re.search(r"кредит|гарант|штраф|[+−—–-]\s*\d|не(?:одобрен|доступ|возмож|разреш)", words):
        return "unsafe wording"
    normalized = re.sub(r"\bразрешена\b", "одобрена", words)
    normalized = re.sub(r"\b(?:как минимум|минимум)\b", "хотя бы", normalized)
    markers = r"\b(?:одобрена|отклонена|хотя бы)\b"
    if re.findall(markers, normalized) != re.findall(markers, template.casefold()):
        return "verdict"
    return None


def _matches_template(text: str, template: str) -> bool:
    return _rejection(text, template) is None


def _explain(template: str) -> tuple[str, str]:
    if not settings.gigachat_credentials:
        return template, "template"
    try:
        amounts = " → ".join(match[1] + (
            "," + match[2] if match[2] and match[2] != "00" else ""
        ) + " ₽" for match in _MONEY.finditer(template))
        prompt = (
            "Ответь только одним коротким предложением на русском языке без кавычек. "
            "Объясни решение простыми словами. Не сокращай список сумм. "
            f"Обязательные суммы в порядке упоминания: {amounts}. Стрелки не печатай. "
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
        reason = _rejection(text, template)
        if reason is None:
            return text, "gigachat"
        logging.getLogger(__name__).warning("GigaChat fallback: rejected %s", reason)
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
