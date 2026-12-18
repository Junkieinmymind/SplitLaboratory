"""One bounded SDK call for rephrasing a prepared educational text."""

import base64
import hashlib
import logging
import os
import ssl
from threading import BoundedSemaphore
from urllib.parse import urlsplit

_log = logging.getLogger(__name__)
_ROOT_SHA256 = "d26d2d0231b7c39f92cc738512ba54103519e4405d68b5bd703e9788ca8ecf31"


def _tls_options(config):
    if config.gigachat_ca_bundle_file:
        return {"ca_bundle_file": config.gigachat_ca_bundle_file}
    encoded = os.getenv("SPLITLAB_GIGA_ROOT_DER_B64", "").strip()
    if not encoded:
        return {}
    der = base64.b64decode(encoded, validate=True)
    if hashlib.sha256(der).hexdigest() != _ROOT_SHA256:
        raise ValueError("Unexpected GigaChat CA fingerprint")
    context = ssl.create_default_context()
    context.load_verify_locations(cadata=der)
    return {"ssl_context": context}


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
        options.update(_tls_options(config))
        with GigaChat(**options) as client:
            response = client.chat.create(prompt)
            return response.messages[0].content[0].text
    except Exception as exc:
        # Never log exception strings, SDK headers, credentials, or request/response bodies.
        code = getattr(exc, "status_code", None)
        reason = "tls" if isinstance(exc.__cause__, ssl.SSLError) or isinstance(exc, ssl.SSLError) else type(exc).__name__
        _log.warning("GigaChat request failed category=%s status=%s",
                     reason, code if type(code) is int else "unknown")
        raise
    finally:
        _slots.release()
