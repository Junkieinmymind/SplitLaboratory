"""Human-readable decision explanations with an optional GigaChat adapter."""

from __future__ import annotations

import json

from splitlab.config import settings


def template_explanation(decision: dict[str, int | str | bool]) -> str:
    limit = int(decision["approved_limit"])
    requested = int(decision["requested_amount"])
    disposable = int(decision["disposable_income"])
    if decision["approved"]:
        return (
            f"Покупка укладывается в учебный лимит: {requested:,} ₽ из доступных "
            f"{limit:,} ₽. После обязательных расходов расчётный свободный доход "
            f"составляет {disposable:,} ₽. Это демонстрационная оценка, а не "
            "одобрение реального кредита."
        ).replace(",", " ")
    if decision["reason_code"] == "limit_below_minimum":
        return (
            f"В этой учебной модели лимит составляет {limit:,} ₽ и ниже "
            "минимального порога 1 000 ₽. Поэтому покупка не проходит проверку. "
            "Это не оценка платёжеспособности реального человека."
        ).replace(",", " ")
    return (
        f"Запрошенная сумма {requested:,} ₽ превышает рассчитанный учебный лимит "
        f"{limit:,} ₽. Свободный доход после обязательных расходов — "
        f"{disposable:,} ₽. Можно выбрать более дешёвый товар или изменить "
        "сценарий в симуляторе."
    ).replace(",", " ")


def explain_decision(
    decision: dict[str, int | str | bool],
) -> tuple[str, str]:
    """Return (explanation, mode). LLM can explain but cannot alter the decision."""
    if not settings.gigachat_credentials:
        return template_explanation(decision), "template"

    try:
        from gigachat import GigaChat

        prompt = (
            "Ты — объясняющий помощник учебного BNPL-симулятора SplitLab. "
            "Объясни решение простым русским языком в 2–4 предложениях. "
            "Используй только факты из JSON. Не меняй лимит, статус одобрения "
            "или суммы; не обещай одобрение реального кредита. Не давай советов "
            "брать кредит. Если покупка не одобрена, спокойно назови причину.\n"
            f"Результат детерминированного расчёта: {json.dumps(decision, ensure_ascii=False)}"
        )
        client_options = {
            "credentials": settings.gigachat_credentials,
            "scope": settings.gigachat_scope,
            "base_url": settings.gigachat_base_url,
            "model": settings.gigachat_model,
            "verify_ssl_certs": True,
        }
        if settings.gigachat_ca_bundle_file:
            client_options["ca_bundle_file"] = settings.gigachat_ca_bundle_file
        with GigaChat(**client_options) as client:
            response = client.chat.create(prompt)
            text = response.messages[0].content[0].text.strip()
        if text:
            return text, "gigachat"
    except Exception:
        # Keep the demo usable even when credentials, quota, network or certificates fail.
        pass
    return template_explanation(decision), "template_fallback"


def template_explanation_minor(decision: dict[str, int | str | bool]) -> str:
    """Render a one-sentence explanation from the minor-unit Risk Engine result."""
    from splitlab.money import format_money

    limit = format_money(int(decision["approved_limit_minor"]))
    requested = format_money(int(decision["requested_amount_minor"]))
    disposable = format_money(int(decision["disposable_income_minor"]))

    if decision["approved"]:
        return (
            f"Покупка на {requested} ₽ укладывается в учебный лимит {limit} ₽; "
            f"свободный доход после обязательных расходов — {disposable} ₽. "
            "Это демонстрационная оценка, а не одобрение реального кредита."
        )
    if decision["reason_code"] == "limit_below_minimum":
        return (
            f"Учебный лимит составляет {limit} ₽ и ниже минимального порога 1 000,00 ₽, "
            "поэтому заявка отклонена."
        )
    return (
        f"Запрошенная сумма {requested} ₽ превышает рассчитанный учебный лимит "
        f"{limit} ₽; это не оценка платёжеспособности реального человека."
    )


def explain_decision_minor(
    decision: dict[str, int | str | bool],
) -> tuple[str, str]:
    """Explain a minor-unit result; the model cannot alter any decision facts."""
    template = template_explanation_minor(decision)
    if not settings.gigachat_credentials:
        return template, "template"

    try:
        from gigachat import GigaChat

        facts = {
            "approved": bool(decision["approved"]),
            "reason_code": str(decision["reason_code"]),
            "approved_limit": str(decision["approved_limit_minor"]),
            "requested_amount": str(decision["requested_amount_minor"]),
            "disposable_income": str(decision["disposable_income_minor"]),
            "history_multiplier": str(decision["history_multiplier"]),
        }
        prompt = (
            "Ты — объясняющий помощник учебного BNPL-симулятора SplitLab. "
            "Сформулируй одно понятное предложение по-русски на основе JSON. "
            "Не меняй решение, коды причин и денежные значения. "
            "Деньги заданы в целых копейках. Не обещай реальный кредит и не давай "
            "финансовых советов.\\n"
            f"Результат детерминированного расчёта: {json.dumps(facts, ensure_ascii=False)}"
        )
        client_options = {
            "credentials": settings.gigachat_credentials,
            "scope": settings.gigachat_scope,
            "base_url": settings.gigachat_base_url,
            "model": settings.gigachat_model,
            "verify_ssl_certs": True,
        }
        if settings.gigachat_ca_bundle_file:
            client_options["ca_bundle_file"] = settings.gigachat_ca_bundle_file
        with GigaChat(**client_options) as client:
            response = client.chat.create(prompt)
            text = response.messages[0].content[0].text.strip()
        if text:
            return text, "gigachat"
    except Exception:
        pass
    return template, "template_fallback"
