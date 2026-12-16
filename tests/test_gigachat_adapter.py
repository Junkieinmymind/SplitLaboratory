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
    reply = SimpleNamespace(content=[SimpleNamespace(text=expected.replace("потому что", "так как"))])
    client.return_value.__enter__.return_value.chat.create.return_value = SimpleNamespace(messages=[reply])
    monkeypatch.setattr(explain, "settings", enabled())
    monkeypatch.setitem(sys.modules, "gigachat", SimpleNamespace(GigaChat=client))
    text, source = asyncio.run(explain.explain_async(decision))
    assert source == "gigachat" and text == reply.content[0].text
    options = client.call_args.kwargs
    assert options["verify_ssl_certs"] is True and options["timeout"] == 3.0
    assert options["max_retries"] == 0 and options["ca_bundle_file"] == "offline-ca.pem"
    prompt = client.return_value.__enter__.return_value.chat.create.call_args.args[0]
    assert expected in prompt and "private-marker" not in prompt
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
