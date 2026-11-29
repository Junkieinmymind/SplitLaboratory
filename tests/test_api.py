from fastapi.testclient import TestClient

from splitlab import api
from splitlab.store import EventStore


def test_health_and_assessment_endpoints(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "event_store", EventStore(tmp_path / "events.sqlite3"))
    client = TestClient(api.app)

    assert client.get("/api/health").json()["status"] == "ok"
    response = client.post(
        "/api/assess",
        json={
            "income": 90_000,
            "monthly_expenses": 35_000,
            "existing_obligations": 10_000,
            "history": "no_history",
            "requested_amount": 10_000,
        },
    )
    assert response.status_code == 200
    assert response.json()["decision"]["approved_limit"] == 10_100
    assert response.json()["explanation"]


def test_simulation_and_minimal_metrics(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "event_store", EventStore(tmp_path / "events.sqlite3"))
    client = TestClient(api.app)
    response = client.post(
        "/api/simulate",
        json={
            "purchase_amount": 1_001,
            "first_payment_date": "2026-12-01",
            "late_days": [0, 1, 0, 0],
        },
    )
    assert response.status_code == 200
    assert response.json()["total_scheduled"] == 1_001
    assert response.json()["late_count"] == 1
    assert client.get("/api/metrics").json() == {
        "assessments": 0,
        "simulations": 1,
        "total_events": 1,
    }


def test_invalid_delay_days_are_rejected_by_api():
    client = TestClient(api.app)
    response = client.post(
        "/api/simulate",
        json={
            "purchase_amount": 1_000,
            "first_payment_date": "2026-12-01",
            "late_days": [0, 0, 91, 0],
        },
    )
    assert response.status_code == 422


def test_products_endpoint_returns_full_synthetic_catalog():
    client = TestClient(api.app)
    response = client.get("/api/products")

    assert response.status_code == 200
    products = response.json()
    assert len(products) == 5
    assert {product["id"] for product in products} == {
        "headphones",
        "keyboard",
        "monitor",
        "books",
        "backpack",
    }
