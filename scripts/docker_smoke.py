"""Black-box smoke checks for the running SplitLab container."""
from __future__ import annotations

import argparse
import json
import os
from typing import Any
from urllib.request import Request, urlopen

BASE_URL = os.environ.get("SPLITLAB_BASE_URL", "http://127.0.0.1:8000")
PRODUCT_IDS = {"headphones", "keyboard", "monitor", "books", "backpack"}


def request_json(
    path: str,
    payload: dict[str, Any] | None = None,
    *,
    headers: dict[str, str] | None = None,
    method: str | None = None,
) -> Any:
    data = json.dumps(payload).encode() if payload is not None else None
    request_headers = {"Accept": "application/json"}
    if payload is not None:
        request_headers["Content-Type"] = "application/json"
    if headers:
        request_headers.update(headers)
    request = Request(
        f"{BASE_URL}{path}",
        data=data,
        headers=request_headers,
        method=method or ("POST" if payload is not None else "GET"),
    )
    with urlopen(request, timeout=10) as response:
        return json.load(response)


def verify_health_and_catalog() -> dict[str, Any]:
    health = request_json("/api/health")
    assert health["status"] == "ok"
    products = request_json("/api/products")
    assert {product["id"] for product in products} == PRODUCT_IDS
    return next(product for product in products if product["id"] == "headphones")


def verify_persistent_metrics() -> None:
    assert request_json("/api/metrics") == {
        "assessments": 1, "simulations": 1, "total_events": 2
    }




def authenticate_docker_smoke_user() -> dict[str, str]:
    username = "docker-smoke-user"
    password = "docker-smoke-password-long"
    registration = request_json(
        "/api/v1/auth/register",
        {"username": username, "password": password, "display_name": "Docker smoke"},
    )
    assert registration["username"] == username
    login = request_json(
        "/api/v1/auth/login",
        {"username": username, "password": password},
    )
    assert login["token_type"].lower() == "bearer"
    return {"Authorization": "Bearer " + login["access_token"]}


def verify_bnpl_api_flow() -> None:
    headers = authenticate_docker_smoke_user()
    wallet = request_json("/api/v1/wallets/me", headers=headers)
    assert wallet["balance"] == "0.00"

    catalogue = request_json("/api/v1/products?page=1&page_size=100", headers=headers)
    product = next(item for item in catalogue["items"] if item["product_id"] == "headphones")
    assert product["price"] == "8000.00"

    limit = request_json(
        "/api/v1/underwriting/me/limit?income=90000.00&monthly_expenses=35000.00&existing_obligations=10000.00",
        headers=headers,
    )
    assert limit["available_limit"] == "10100.00"

    topup = request_json(
        "/api/v1/wallets/me/topup",
        {"amount": "10000.00", "idempotency_key": "docker-smoke-topup"},
        headers=headers,
    )
    assert topup["balance"] == "10000.00"

    repeated_topup = request_json(
        "/api/v1/wallets/me/topup",
        {"amount": "10000.00", "idempotency_key": "docker-smoke-topup"},
        headers=headers,
    )
    assert repeated_topup["already_processed"] is True
    assert repeated_topup["balance"] == "10000.00"

    application = request_json(
        "/api/v1/underwriting/applications",
        {
            "product_id": "headphones",
            "profile": {
                "income": "90000.00",
                "monthly_expenses": "35000.00",
                "existing_obligations": "10000.00",
            },
            "profile_storage_consent": False,
            "first_due_date": "2026-12-20",
        },
        headers=headers,
    )
    assert application["decision"]["status"] == "approved"
    assert application["order"] is not None
    installments = application["order"]["payment_plan"]["installments"]
    assert len(installments) == 4
    assert [item["amount"] for item in installments] == ["2000.00"] * 4

    paid = request_json(
        "/api/v1/installments/" + installments[0]["installment_id"] + "/pay",
        headers={**headers, "Idempotency-Key": "docker-smoke-payment"},
        method="POST",
    )
    assert paid["principal"] == "2000.00"
    assert paid["wallet_balance"] == "8000.00"
    assert paid["installment_status"] == "paid"

    assert request_json("/api/v1/wallets/me", headers=headers)["balance"] == "8000.00"
    assert request_json("/api/v1/orders?page=1&page_size=100", headers=headers)["total"] == 1
    assert request_json("/api/v1/installments?page=1&page_size=100", headers=headers)["total"] == 4
    assert request_json("/api/v1/payments?page=1&page_size=100", headers=headers)["total"] == 1
    assert request_json("/api/v1/wallets/me/transactions?page=1&page_size=100", headers=headers)["total"] == 2
    assert request_json("/api/v1/reminders?page=1&page_size=100", headers=headers)["total"] == 0


def verify_persistent_bnpl_flow() -> None:
    username = "docker-smoke-user"
    password = "docker-smoke-password-long"
    login = request_json(
        "/api/v1/auth/login",
        {"username": username, "password": password},
    )
    headers = {"Authorization": "Bearer " + login["access_token"]}

    assert request_json("/api/v1/wallets/me", headers=headers)["balance"] == "8000.00"
    assert request_json("/api/v1/orders?page=1&page_size=100", headers=headers)["total"] == 1
    installment_data = request_json("/api/v1/installments?page=1&page_size=100", headers=headers)
    assert installment_data["total"] == 4
    assert [item["status"] for item in installment_data["items"]].count("paid") == 1
    assert request_json("/api/v1/payments?page=1&page_size=100", headers=headers)["total"] == 1
    ledger = request_json("/api/v1/wallets/me/transactions?page=1&page_size=100", headers=headers)
    assert ledger["total"] == 2
    assert sum(int(item["amount"].replace(".", "")) for item in ledger["items"]) == 800000
    repeated_payment = request_json(
        "/api/v1/installments/" + installment_data["items"][0]["installment_id"] + "/pay",
        headers={**headers, "Idempotency-Key": "docker-smoke-payment"},
        method="POST",
    )
    assert repeated_payment["already_processed"] is True
    assert repeated_payment["wallet_balance"] == "8000.00"
    assert request_json("/api/v1/reminders?page=1&page_size=100", headers=headers)["total"] == 0


def run_smoke_flow() -> None:
    product = verify_health_and_catalog()
    assert request_json("/api/metrics") == {
        "assessments": 0, "simulations": 0, "total_events": 0
    }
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
    verify_bnpl_api_flow()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-persistent", action="store_true")
    args = parser.parse_args()
    if args.verify_persistent:
        verify_health_and_catalog()
        verify_persistent_metrics()
        verify_persistent_bnpl_flow()
        print("HTTP restart smoke passed; SQLite retained legacy events, wallet, order, installments, payment and ledger.")
    else:
        run_smoke_flow()
        print("HTTP API smoke passed for legacy assessment/simulation and authenticated BNPL wallet/order/payment flow.")


if __name__ == "__main__":
    main()
