"""Black-box smoke checks for the running SplitLab container."""

from __future__ import annotations

import argparse
import json
import os
from typing import Any
from urllib.request import Request, urlopen

BASE_URL = os.environ.get("SPLITLAB_BASE_URL", "http://127.0.0.1:8000")
PRODUCT_IDS = {"headphones", "keyboard", "monitor", "books", "backpack"}

# CI-only credentials. The container receives a dedicated ephemeral database
# volume and test-only signing key; these values must never be reused in prod.
SMOKE_USERNAME = "docker_smoke"
SMOKE_PASSWORD = "smoke-test-password-123!"
SMOKE_TOPUP_AMOUNT = "123.45"
SMOKE_TOPUP_KEY = "docker-smoke-wallet-credit"


def request_json_with_status(
    path: str,
    payload: dict[str, Any] | None = None,
    *,
    headers: dict[str, str] | None = None,
) -> tuple[int, Any]:
    data = json.dumps(payload).encode() if payload is not None else None
    request_headers = {"Content-Type": "application/json"}
    if headers:
        request_headers.update(headers)
    request = Request(
        f"{BASE_URL}{path}",
        data=data,
        headers=request_headers,
    )
    with urlopen(request, timeout=5) as response:
        return response.status, json.load(response)


def request_json(
    path: str,
    payload: dict[str, Any] | None = None,
    *,
    headers: dict[str, str] | None = None,
) -> Any:
    return request_json_with_status(path, payload, headers=headers)[1]


def verify_health_and_catalog() -> dict[str, Any]:
    health = request_json("/api/health")
    assert health["status"] == "ok"
    products = request_json("/api/products")
    assert {product["id"] for product in products} == PRODUCT_IDS
    return next(product for product in products if product["id"] == "headphones")


def login_smoke_user(*, register: bool) -> dict[str, str]:
    if register:
        status_code, created = request_json_with_status(
            "/api/v1/auth/register",
            {
                "username": SMOKE_USERNAME,
                "password": SMOKE_PASSWORD,
                "display_name": "Docker smoke",
            },
        )
        assert status_code == 201, created
        assert created["role"] == "user"
        assert "password_hash" not in created

    status_code, token = request_json_with_status(
        "/api/v1/auth/login",
        {"username": SMOKE_USERNAME, "password": SMOKE_PASSWORD},
    )
    assert status_code == 200
    assert token["token_type"] == "bearer"
    return {"Authorization": f"Bearer {token['access_token']}"}


def verify_wallet_and_ledger(headers: dict[str, str]) -> None:
    wallet = request_json("/api/v1/wallets/me", headers=headers)
    assert wallet["balance"] == SMOKE_TOPUP_AMOUNT
    assert "balance_minor" not in wallet

    ledger = request_json(
        "/api/v1/wallets/me/transactions?page=1&page_size=10",
        headers=headers,
    )
    assert ledger["total"] == 1
    assert len(ledger["items"]) == 1
    assert ledger["items"][0]["kind"] == "topup"
    assert ledger["items"][0]["amount"] == SMOKE_TOPUP_AMOUNT


def verify_persistent_metrics() -> None:
    assert request_json("/api/metrics") == {
        "assessments": 1, "simulations": 1, "total_events": 2
    }


def run_smoke_flow() -> None:
    product = verify_health_and_catalog()
    assert request_json("/api/metrics") == {
        "assessments": 0, "simulations": 0, "total_events": 0
    }

    auth_headers = login_smoke_user(register=True)
    empty_wallet = request_json("/api/v1/wallets/me", headers=auth_headers)
    assert empty_wallet["balance"] == "0.00"

    topup_status, topup = request_json_with_status(
        "/api/v1/wallets/me/topup",
        {"amount": SMOKE_TOPUP_AMOUNT, "idempotency_key": SMOKE_TOPUP_KEY},
        headers=auth_headers,
    )
    assert topup_status == 201, topup
    assert topup["balance"] == SMOKE_TOPUP_AMOUNT
    assert topup["already_processed"] is False

    replay_status, replay = request_json_with_status(
        "/api/v1/wallets/me/topup",
        {"amount": SMOKE_TOPUP_AMOUNT, "idempotency_key": SMOKE_TOPUP_KEY},
        headers=auth_headers,
    )
    assert replay_status == 200, replay
    assert replay["balance"] == SMOKE_TOPUP_AMOUNT
    assert replay["already_processed"] is True
    verify_wallet_and_ledger(auth_headers)

    assessment = request_json("/api/assess", {
        "income": 90_000, "monthly_expenses": 35_000,
        "existing_obligations": 10_000, "history": "no_history",
        "requested_amount": product["price"],
    })
    assert assessment["decision"]["approved"]
    assert assessment["decision"]["approved_limit"] >= product["price"]
    assert assessment["explanation"]

    schedule = request_json("/api/simulate", {
        "purchase_amount": product["price"],
        "first_payment_date": "2026-12-01",
        "late_days": [0, 0, 2, 0],
    })
    installments = schedule["installments"]
    assert len(installments) == 4
    assert sum(item["amount"] for item in installments) == product["price"]
    assert [item["status"] for item in installments] == [
        "on_time", "on_time", "late", "on_time"
    ]
    assert schedule["late_count"] == 1
    assert request_json("/api/metrics") == {
        "assessments": 1, "simulations": 1, "total_events": 2
    }


def verify_domain_persistence_after_restart() -> None:
    verify_health_and_catalog()
    verify_persistent_metrics()

    # Obtain a fresh JWT after the container restart; the account and wallet
    # are expected to survive because the same Docker volume is reattached.
    auth_headers = login_smoke_user(register=False)
    verify_wallet_and_ledger(auth_headers)
    print("HTTP restart smoke passed; SQLite retained demo events, user, wallet and ledger.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-persistent", action="store_true")
    args = parser.parse_args()
    if args.verify_persistent:
        verify_domain_persistence_after_restart()
    else:
        run_smoke_flow()
        print("HTTP API smoke passed for legacy routes, registration, wallet, top-up and ledger.")


if __name__ == "__main__":
    main()
