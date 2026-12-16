"""Administrative counts must use real UTC dates and never return account data."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from splitlab import timeline
from splitlab.api import create_app
from splitlab.pilot import percentage

REPORT = "/api/v1/admin/analytics"


def account(client, name):
    payload = {"username": name, "password": "synthetic password"}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    token = client.post("/api/v1/auth/login", json=payload).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def change(path, statement, params=()):
    with closing(sqlite3.connect(path)) as db:
        db.execute(statement, params)
        db.commit()


def test_window_permissions_and_empty_sample(tmp_path):
    path = tmp_path / "pilot.sqlite3"
    with TestClient(create_app(path, auth_secret_key="a"*48)) as client:
        who = account(client, "operator_fixture")
        assert client.get(REPORT).status_code == 401
        assert client.get(REPORT, headers=who).status_code == 403
        change(path, "UPDATE users SET role='admin'")
        response = client.get(REPORT, headers=who)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        empty = response.json()
        assert len(empty["days"]) == 7 and not any(empty["totals"].values())
        assert empty["approval_percent"] is empty["completion_percent"] is empty["on_time_percent"] is None
        first = datetime.fromisoformat(empty["from"]).replace(tzinfo=UTC)
        for label, days in [("before", -1), ("start", 0), ("end", 6), ("after", 7)]:
            account(client, label)
            change(path, "UPDATE users SET created_at=? WHERE username=?",
                   ((first + timedelta(days=days)).isoformat(" "), label))
        report = client.get(REPORT, headers=who).json()
        assert [d["registrations"] for d in report["days"]] == [1, 0, 0, 0, 0, 0, 1]
        assert report["totals"]["registrations"] == 2
        change(path, "UPDATE users SET role='user' WHERE username='operator_fixture'")
        assert client.get(REPORT, headers=who).status_code == 403


def test_recorded_days_replays_and_cancellations(tmp_path, monkeypatch):
    path = tmp_path / "test.sqlite3"
    clock = datetime(2035, 6, 12, 12, tzinfo=UTC)

    async def fixed_time(user_id, connection=None):
        return clock

    monkeypatch.setattr(timeline, "business_now", fixed_time)
    with TestClient(create_app(path, auth_secret_key="a"*48)) as client:
        admin = account(client, "pilot_operator")
        change(path, "UPDATE users SET role='admin'")
        user = account(client, "private_marker")
        body = {"product_id": "headphones", "first_due_date": clock.date().isoformat(),
                "profile": {"income": "90000.00", "monthly_expenses": "35000.00",
                            "existing_obligations": "10000.00"}}
        url = "/api/v1/underwriting/applications"
        headers = user | {"Idempotency-Key": "purchase-once"}
        order = client.post(url, headers=headers, json=body).json()["order"]
        assert client.post(url, headers=headers, json=body).json()["order"] == order
        reject = client.post(url, headers=user, json=body | {"product_id": "monitor"})
        assert reject.json()["decision"]["status"] == "rejected"
        clock += timedelta(days=1)
        assert client.post("/api/v1/wallets/me/topup", headers=user,
                           json={"amount": "8000.00", "idempotency_key": "test"}).status_code == 201
        for part in order["payment_plan"]["installments"]:
            route = "/api/v1/installments/" + part["installment_id"] + "/pay"
            headers = user | {"Idempotency-Key": part["installment_id"]}
            assert client.post(route, headers=headers).status_code == 200
            assert client.post(route, headers=headers).json()["already_processed"]
        result = client.get(REPORT, headers=admin)
        assert all(field not in result.text for field in [
            "private_marker", "pilot_operator", "user_id", "order_id", "90000", "telegram",
            "installment_id", "income", "username", "password",
        ])
        report = result.json()
        assert report["totals"] == {
            "registrations": 1, "applications": 2, "approved": 1, "rejected": 1,
            "orders": 1, "completed_orders": 1, "payments": 4, "paid_late": 1,
        }
        assert report["approval_percent"] == 50 and report["completion_percent"] == 100
        assert report["on_time_percent"] == 75
        assert sum(day["payments"] for day in report["days"]) == 4
        assert "2035" not in result.text
        change(path, "UPDATE orders SET status='cancelled'")
        cancelled = client.get(REPORT, headers=admin).json()
        assert cancelled["totals"]["applications"] == 2
        assert cancelled["totals"]["orders"] == cancelled["totals"]["payments"] == 0
        assert cancelled["on_time_percent"] is None


def test_percentage_boundaries():
    assert percentage(0, 0) is None
    assert percentage(0, 1) == 0
    assert percentage(1, 8) == 13
    assert percentage(2, 3) == 67
