"""User-scoped hidden products that do not change the shared catalogue.

Custom products are stored in the existing ``products`` table with
``is_active=False`` and a deterministic identifier bound to the owner. The
regular catalogue only reads active products, so these rows stay private
without a schema change. Ownership is verified from the identifier prefix,
which includes the full 36-character user identifier.
"""

from __future__ import annotations

import hashlib

CUSTOM_PRODUCT_PREFIX = "custom-"
CUSTOM_PRODUCT_CATEGORY = "Свои товары"
CUSTOM_PRODUCT_DESCRIPTION = "Свой товар для учебной заявки. Виден только владельцу."
MAX_CUSTOM_PRODUCTS = 20


def custom_product_id(user_id: str, name: str, price_minor: int) -> str:
    """Return a stable identifier for one owner's name and price pair."""
    digest = hashlib.sha256(
        f"{user_id}\0{name}\0{price_minor}".encode()
    ).hexdigest()[:12]
    return f"{CUSTOM_PRODUCT_PREFIX}{user_id}-{digest}"


def custom_product_prefix(user_id: str) -> str:
    return f"{CUSTOM_PRODUCT_PREFIX}{user_id}-"


def is_custom_product_owned_by(product_id: str, user_id: str) -> bool:
    return product_id.startswith(custom_product_prefix(user_id))
