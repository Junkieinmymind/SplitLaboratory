"""One bounded SDK call for rephrasing a prepared educational text."""

from threading import BoundedSemaphore
from urllib.parse import urlsplit

_slots = BoundedSemaphore(3)


def complete(prompt, config):
    if not config.gigachat_credentials:
        return None
    endpoint = urlsplit(config.gigachat_base_url)
    if endpoint.scheme != "https" or not endpoint.hostname or endpoint.username is not None:
        raise ValueError("GigaChat requires HTTPS")
    if not _slots.acquire(blocking=False):
        raise TimeoutError("GigaChat busy")
    try:
        from gigachat import GigaChat

        options = {
            "credentials": config.gigachat_credentials,
            "scope": config.gigachat_scope,
            "base_url": config.gigachat_base_url,
            "model": config.gigachat_model,
            "verify_ssl_certs": True,
            "timeout": 3.0,
            "max_retries": 0,
        }
        if config.gigachat_ca_bundle_file:
            options["ca_bundle_file"] = config.gigachat_ca_bundle_file
        with GigaChat(**options) as client:
            response = client.chat.create(prompt)
            return response.messages[0].content[0].text
    finally:
        _slots.release()
