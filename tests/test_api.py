import json
import sqlite3
from datetime import UTC, datetime
from importlib.resources import files

from fastapi.testclient import TestClient

from splitlab.api import create_app


def _assessment_payload() -> dict[str, object]:
    return {
        "income": 90_000,
        "monthly_expenses": 35_000,
        "existing_obligations": 10_000,
        "history": "no_history",
        "requested_amount": 10_000,
    }


def test_health_and_assessment_endpoints(tmp_path):
    with TestClient(create_app(tmp_path / "assessment.sqlite3")) as client:
        assert client.get("/api/health").json()["status"] == "ok"

        response = client.post("/api/assess", json=_assessment_payload())

        assert response.status_code == 200
        assert response.json()["decision"]["approved_limit"] == 10_100
        assert response.json()["explanation"]
        assert client.get("/api/metrics").json() == {
            "assessments": 1,
            "simulations": 0,
            "total_events": 1,
        }


def test_health_fails_when_database_probe_fails(tmp_path, monkeypatch):
    async def fail_database_probe():
        raise RuntimeError("database unavailable")

    monkeypatch.setattr("splitlab.api.check_database_connection", fail_database_probe)
    with TestClient(
        create_app(tmp_path / "unavailable.sqlite3"), raise_server_exceptions=False
    ) as client:
        assert client.get("/api/health").status_code == 503


def test_simulation_and_minimal_metrics(tmp_path):
    with TestClient(create_app(tmp_path / "simulation.sqlite3")) as client:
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


def test_invalid_delay_days_are_rejected_by_api(tmp_path):
    with TestClient(create_app(tmp_path / "invalid.sqlite3")) as client:
        response = client.post(
            "/api/simulate",
            json={
                "purchase_amount": 1_000,
                "first_payment_date": "2026-12-01",
                "late_days": [0, 0, 91, 0],
            },
        )

        assert response.status_code == 422


def test_products_endpoint_returns_full_synthetic_catalog(tmp_path):
    with TestClient(create_app(tmp_path / "products.sqlite3")) as client:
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


def test_existing_sqlite_event_table_is_preserved_and_remains_writable(tmp_path):
    database_path = tmp_path / "legacy.sqlite3"
    connection = sqlite3.connect(database_path)
    connection.execute(
        """CREATE TABLE demo_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            event_type TEXT NOT NULL,
            outcome TEXT NOT NULL DEFAULT ''
        )"""
    )
    connection.execute(
        "INSERT INTO demo_events(created_at, event_type, outcome) VALUES (?, ?, ?)",
        (datetime.now(UTC).isoformat(), "assessment", "approved"),
    )
    connection.commit()
    connection.close()

    with TestClient(create_app(database_path)) as client:
        assert client.get("/api/metrics").json() == {
            "assessments": 1,
            "simulations": 0,
            "total_events": 1,
        }
        response = client.post(
            "/api/simulate",
            json={
                "purchase_amount": 4_000,
                "first_payment_date": "2026-12-01",
                "late_days": [0, 0, 0, 0],
            },
        )
        assert response.status_code == 200
        assert client.get("/api/metrics").json() == {
            "assessments": 1,
            "simulations": 1,
            "total_events": 2,
        }


def test_event_metrics_persist_after_application_restart(tmp_path):
    database_path = tmp_path / "persistent.sqlite3"

    with TestClient(create_app(database_path)) as first_client:
        response = first_client.post("/api/assess", json=_assessment_payload())
        assert response.status_code == 200

    with TestClient(create_app(database_path)) as second_client:
        assert second_client.get("/api/metrics").json() == {
            "assessments": 1,
            "simulations": 0,
            "total_events": 1,
        }
 
def test_boolean_money_values_and_delays_are_rejected(tmp_path):
    with TestClient(create_app(tmp_path / "strict-values.sqlite3")) as client:
        assessment = _assessment_payload()
        assessment["income"] = True
        assert client.post("/api/assess", json=assessment).status_code == 422

        simulation = {
            "purchase_amount": 1_000,
            "first_payment_date": "2026-12-01",
            "late_days": [0, 0, True, 0],
        }
        assert client.post("/api/simulate", json=simulation).status_code == 422


def test_product_catalog_is_part_of_the_installed_package():
    catalog = files("splitlab").joinpath("data", "products.json")
    assert catalog.is_file()
    product_ids = {
        item["id"]
        for item in json.loads(catalog.read_text(encoding="utf-8"))
    }
    assert product_ids == {
        "headphones",
        "keyboard",
        "monitor",
        "books",
        "backpack",
    }


def test_health_returns_service_unavailable_when_database_is_down(tmp_path, monkeypatch):
    class BrokenConnection:
        async def execute_query(self, query):
            raise RuntimeError("database unavailable")

    with TestClient(create_app(tmp_path / "unavailable.sqlite3")) as client:
        monkeypatch.setattr("splitlab.api.connections.get", lambda alias: BrokenConnection())
        response = client.get("/api/health")

    assert response.status_code == 503
    assert response.json()["detail"] == "database_unavailable"
