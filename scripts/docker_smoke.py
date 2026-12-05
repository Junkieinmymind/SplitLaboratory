
"""Black-box smoke checks for the running SplitLab container."""

from __future__ import annotations

import argparse
import json
import os
from typing import Any
from urllib.request import Request, urlopen

BASE_URL = os.environ.get("SPLITLAB_BASE_URL", "http://127.0.0.1:8000")
PRODUCT_IDS = {"headphones", "keyboard", "monitor", "books", "backpack"}


def request_json(path: str, payload: dict[str, Any] | None = None) -> Any:
    data = json.dumps(payload).encode() if payload is not None else None
    request = Request(
        f"{BASE_URL}{path}",
        data=data,
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=5) as response:
        return json.load(response)


def verify_health_and_catalog() -> dict[str, Any]:
    health = request_json("/api/health")
    assert health["status"] == "ok"

    products = request_json("/api/products")
    assert {product["id"] for product in products} == PRODUCT_IDS
    return next(product for product in products if product["id"] == "headphones")


def verify_persistent_metrics() -> None:
    metrics = request_json("/api/metrics")
    assert metrics == {
        "assessments": 1,
        "simulations": 1,
        "total_events": 2,
    }


def run_smoke_flow() -> None:
    product = verify_health_and_catalog()
    assert request_json("/api/metrics") == {
        "assessments": 0,
        "simulations": 0,
        "total_events": 0,
    }

    assessment = request_json(
        "/api/assess",
        {
            "income": 90_000,
            "monthly_expenses": 35_000,
            "existing_obligations": 10_000,
            "history": "no_history",
            "requested_amount": product["price"],
        },
    )
    assert assessment["decision"]["approved"]
    assert assessment["decision"]["approved_limit"] >= product["price"]
    assert assessment["explanation"]

    schedule = request_json(
        "/api/simulate",
        {
            "purchase_amount": product["price"],
            "first_payment_date": "2026-12-01",
            "late_days": [0, 0, 2, 0],
        },
    )
    installments = schedule["installments"]
    assert len(installments) == 4
    assert sum(item["amount"] for item in installments) == product["price"]
    assert [item["status"] for item in installments] == [
        "on_time",
        "on_time",
        "late",
        "on_time",
    ]
    assert schedule["late_count"] == 1
    assert request_json("/api/metrics") == {
        "assessments": 1,
        "simulations": 1,
        "total_events": 2,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-persistent", action="store_true")
    args = parser.parse_args()

    if args.verify_persistent:
        verify_health_and_catalog()
        verify_persistent_metrics()
        print("HTTP restart smoke passed; SQLite retained both events.")
    else:
        run_smoke_flow()
        print("HTTP API smoke passed for health, catalog, assessment, and schedule.")


if __name__ == "__main__":
    main()
