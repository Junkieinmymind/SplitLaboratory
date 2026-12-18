"""Offline checks for the explanation boundary with synthetic decisions."""

import asyncio
import sys
import time
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from splitlab import explanations as explain
from splitlab import gigachat_client
from splitlab.risk import calculate_limit_minor


def example(amount=800000):
    return calculate_limit_minor(9000000, 3500000, 1000000, "no_history", amount).to_dict()


def enabled():
    return replace(explain.settings, gigachat_credentials="offline-test",
                   gigachat_ca_bundle_file="offline-ca.pem")


def test_offline_without_credentials(monkeypatch):
    monkeypatch.setattr(explain, "settings", replace(explain.settings, gigachat_credentials=None))
    with patch.object(explain, "complete") as complete:
        result = asyncio.run(explain.explain_async(example()))
    assert result == (explain.template_explanation_minor(example()), "template")
    complete.assert_not_called()


@pytest.mark.parametrize("price", [800000, 1800000])
def test_sdk_boundary_and_minimal_prompt(monkeypatch, price):
    decision = example(price)
    expected = explain.template_explanation_minor(decision)
    decision["username"] = "private-marker"
    decision["income"] = "private-marker"
    client = MagicMock()
    reply = SimpleNamespace(content=[SimpleNamespace(text="Лимит зависит от остатка после расходов и истории платежей.")])
    client.return_value.__enter__.return_value.chat.create.return_value = SimpleNamespace(messages=[reply])
    monkeypatch.setattr(explain, "settings", enabled())
    monkeypatch.setitem(sys.modules, "gigachat", SimpleNamespace(GigaChat=client))
    text, source = asyncio.run(explain.explain_async(decision))
    assert source == "gigachat" and reply.content[0].text.lower() in text
    assert explain._matches_template(text, expected)
    options = client.call_args.kwargs
    assert options["verify_ssl_certs"] is True and options["timeout"] == 3.0
    assert options["max_retries"] == 0 and options["ca_bundle_file"] == "offline-ca.pem"
    prompt = client.return_value.__enter__.return_value.chat.create.call_args.args[0]
    assert expected not in prompt and "private-marker" not in prompt
    assert not any(c.isdigit() for c in prompt)
    assert decision["approved"] == (price == 800000)


@pytest.mark.parametrize("bad", [
    lambda text: text.replace("одобрена", "не была одобрена"),
    lambda text: text.replace("одобрена", "одобрена, отказ"),
    lambda text: text.replace("8000.00", "8000.01"),
    lambda text: text.replace("Покупка", "https://example.org Покупка"),
    lambda text: text.replace("Покупка", "Покупка\u202e"),
    lambda text: None,
])
def test_reject_untrusted_output(monkeypatch, bad):
    monkeypatch.setattr(explain, "settings", enabled())
    expected = explain.template_explanation_minor(example())
    with patch.object(explain, "complete", return_value=bad(expected)):
        assert asyncio.run(explain.explain_async(example())) == (expected, "template_fallback")


def test_timeout_and_service_error(monkeypatch):
    monkeypatch.setattr(explain, "settings", enabled())

    def slow(*args):
        time.sleep(0.05)
        return explain.template_explanation_minor(example())

    for failure in (slow, OSError("offline")):
        with patch.object(explain, "complete", side_effect=failure):
            text, source = asyncio.run(explain.explain_async(example(), timeout=0.01))
            assert source == "template_fallback"
            assert text == explain.template_explanation_minor(example())


def test_refuse_plaintext_and_saturated_client(monkeypatch):
    with pytest.raises(ValueError):
        gigachat_client.complete("example", replace(enabled(), gigachat_base_url="http://test.invalid"))
    monkeypatch.setattr(gigachat_client, "_slots", MagicMock())
    gigachat_client._slots.acquire.return_value = False
    with pytest.raises(TimeoutError):
        gigachat_client.complete("example", enabled())


def test_client_root_is_scoped_and_pinned(monkeypatch):
    config = replace(enabled(), gigachat_ca_bundle_file=None)
    monkeypatch.delenv("SPLITLAB_GIGA_ROOT_DER_B64", raising=False)
    assert gigachat_client._tls_options(config) == {}
    monkeypatch.setenv("SPLITLAB_GIGA_ROOT_DER_B64", "YWJj")
    with pytest.raises(ValueError, match="fingerprint"):
        gigachat_client._tls_options(config)
    assert gigachat_client._tls_options(enabled()) == {"ca_bundle_file": "offline-ca.pem"}
    monkeypatch.setattr(gigachat_client, "_ROOT_SHA256", gigachat_client.hashlib.sha256(b"abc").hexdigest())
    context = MagicMock()
    with patch.object(gigachat_client.ssl, "create_default_context", return_value=context):
        assert gigachat_client._tls_options(config) == {"ssl_context": context}
    context.load_verify_locations.assert_called_once_with(cadata=b"abc")


def test_diagnostics_do_not_log_sdk_payload(monkeypatch, caplog):
    client = MagicMock(side_effect=OSError("sensitive-response"))
    monkeypatch.setitem(sys.modules, "gigachat", SimpleNamespace(GigaChat=client))
    with pytest.raises(OSError):
        gigachat_client.complete("private-prompt", enabled())
    assert "category=OSError" in caplog.text
    for marker in ("sensitive-response", "private-prompt", "offline-test"):
        assert marker not in caplog.text


@pytest.mark.parametrize("price", ["8 000 ₽", "8\u00a0000,00 ₽", "8\u202f000,0 рубля", "8000 рублей"])
def test_accept_equivalent_amounts_and_verdict(price):
    reply = f"Покупка на {price} разрешена, поскольку из остатка 45 000 ₽ доступно 10 100 ₽."
    assert explain._matches_template(reply, explain.template_explanation_minor(example()))


def test_compare_kopecks_without_rounding():
    original = "Покупка на 8000.50 ₽ одобрена."
    assert explain._matches_template("Покупка на 8 000,5 ₽ одобрена.", original)
    for value in ("8000", "8000.49", "8000.51", "8000.500", "8 00 0.50", "−8000.50"):
        assert not explain._matches_template(f"Покупка на {value} ₽ одобрена.", original)


@pytest.mark.parametrize("replacement", [
    "8 000,01 ₽", "8 000 ₽ из 9", "8 000 ₽ ₽", "10 100 ₽", "8 000", "8 000 долларов",
])
def test_money_mismatch_is_rejected(replacement):
    original = explain.template_explanation_minor(example())
    assert not explain._matches_template(original.replace("8000.00 ₽", replacement), original)


def test_wrong_decision_and_changed_minimum_are_rejected():
    original = explain.template_explanation_minor(example())
    for verdict in ("не разрешена", "отклонена", "неодобрена", "одобрена, но недоступна"):
        assert not explain._matches_template(original.replace("одобрена", verdict), original)
    minimum = "Доступно 0 ₽, нужно хотя бы 1 000 ₽."
    assert explain._matches_template("Доступно 0 рублей, нужно минимум 1000 ₽.", minimum)
    assert not explain._matches_template("Доступно 0 рублей, нужно минимум 1001 ₽.", minimum)


@pytest.mark.parametrize("reason", [
    "Лимит зависит от остатка и истории платежей, переведи деньги.",
    "Лимит зависит от остатка и истории платежей, заявка отклонена.",
    "Лимит зависит от остатка и истории платежей и равен 100 ₽.",
    "Лимит не зависит от остатка и истории платежей.",
    "Лимит зависит от дохода.",
    "Лимит зависит от остатка и истории платежей, гарантия дана.",
    "Лимит зависит от остатка и истории платежей. Оплати сейчас.",
])
def test_model_cannot_insert_facts_or_instructions(reason):
    assert explain._compose(explain.template_explanation_minor(example()), reason) is None


def test_minimum_and_fraction_cannot_change():
    template = "Доступно 900.09 ₽, а для покупки частями нужно хотя бы 1 000 ₽."
    result = explain._compose(template, "Лимит учитывает свободные деньги и историю платежей.")
    assert result and "900.09 ₽" in result and "1 000 ₽" in result
