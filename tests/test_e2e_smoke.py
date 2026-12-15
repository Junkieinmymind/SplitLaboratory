from fastapi.testclient import TestClient

from splitlab.api import create_app


def test_legacy_bnpl_smoke_flow_and_event_history(tmp_path):
    database_path = tmp_path / "smoke.sqlite3"

    with TestClient(create_app(database_path)) as client:
        assert client.get("/api/health").json()["status"] == "ok"

        catalog_response = client.get("/api/products")
        assert catalog_response.status_code == 200
        products = catalog_response.json()
        assert len(products) == 5
        product = next(item for item in products if item["id"] == "headphones")

        assessment_response = client.post(
            "/api/assess",
            json={
                "income": 90_000,
                "monthly_expenses": 35_000,
                "existing_obligations": 10_000,
                "history": "no_history",
                "requested_amount": product["price"],
            },
        )
        assert assessment_response.status_code == 200
        decision = assessment_response.json()["decision"]
        assert decision["approved"]
        assert decision["approved_limit"] >= product["price"]

        simulation_response = client.post(
            "/api/simulate",
            json={
                "purchase_amount": product["price"],
                "first_payment_date": "2026-12-01",
                "late_days": [0, 0, 2, 0],
            },
        )
        assert simulation_response.status_code == 200
        schedule = simulation_response.json()

        installments = schedule["installments"]
        assert schedule["installment_count"] == 4
        assert len(installments) == 4
        assert sum(item["amount"] for item in installments) == product["price"]
        assert [item["status"] for item in installments] == [
            "on_time",
            "on_time",
            "late",
            "on_time",
        ]
        assert schedule["late_count"] == 1
        assert client.get("/api/metrics").json() == {
            "assessments": 1,
            "simulations": 1,
            "total_events": 2,
        }

    with TestClient(create_app(database_path)) as restarted_client:
        assert restarted_client.get("/api/health").json()["status"] == "ok"
        assert restarted_client.get("/api/products").json() == products
        assert restarted_client.get("/api/metrics").json() == {
            "assessments": 1,
            "simulations": 1,
            "total_events": 2,
        }
