from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from splitlab import timeline
from splitlab.api import create_app


def test_overdue_to_paid_late_without_sql(tmp_path, monkeypatch):
    now = datetime(2032, 2, 28, 12, tzinfo=UTC)

    async def fixed_time(user_id, connection=None):
        return now

    monkeypatch.setattr(timeline, "business_now", fixed_time)
    profile = {"income": "90000.00", "monthly_expenses": "35000.00",
               "existing_obligations": "10000.00"}
    with TestClient(create_app(tmp_path / "clock.sqlite3", auth_secret_key="a"*48)) as c:
        def account(name):
            body = {"username": name, "password": "a synthetic password"}
            assert c.post("/api/v1/auth/register", json=body).status_code == 201
            token = c.post("/api/v1/auth/login", json=body).json()["access_token"]
            return {"Authorization": f"Bearer {token}"}

        h, other = account("test_user"), account("other_user")
        path = "/api/v1/underwriting/applications"
        alerts = "/api/v1/reminders?status=pending"
        body = {"product_id": "headphones", "profile": profile}
        assert c.post(path, headers=h, json=body | {"first_due_date": "9999-12-31"}).status_code == 422
        order = c.post(path, headers=h, json=body | {"first_due_date": now.date().isoformat()}).json()["order"]
        parts = order["payment_plan"]["installments"]
        assert c.get(alerts, headers=h).json()["items"][0]["kind"] == "upcoming"
        assert c.get(alerts, headers=other).json()["total"] == 0
        now += timedelta(days=1)
        assert c.post(path, headers=h, json=body).json()["decision"]["reason_code"] == "OVERDUE_ACTIVE"
        summary = "/api/v1/users/me/summary"
        stats = c.get(summary, headers=h).json()
        assert stats["overdue"] == 1 and stats["outstanding"] == "8000.00"
        assert stats["on_time_percent"] is None and stats["paid_amount"] == "0.00"
        assert c.get(summary, headers=other).json()["total"] == 0
        assert c.post("/api/v1/underwriting/me/limit", headers=h, json=profile).json()["blocked_by_overdue"]
        for _ in range(2):
            rows = c.get(alerts, headers=h).json()["items"]
            assert len(rows) == 1 and rows[0]["kind"] == "overdue"
        pay = "/api/v1/installments/" + parts[0]["installment_id"] + "/pay"
        headers = h | {"Idempotency-Key": "late-1"}
        assert c.post(pay, headers=headers).status_code == 409
        assert c.post("/api/v1/wallets/me/topup", headers=h,
                      json={"amount": "8000.00", "idempotency_key": "seed"}).status_code == 201
        assert c.post(pay, headers=headers).json()["installment_status"] == "paid_late"
        assert c.post(pay, headers=headers).json()["already_processed"]
        assert c.get(alerts, headers=h).json()["total"] == 0
        quote = "/api/v1/underwriting/me/limit"
        assert c.post(quote, headers=h, json=profile).json()["available_limit"] == "5400.00"
        assert c.post(quote, headers=other, json=profile).json()["available_limit"] == "10100.00"
        for part in parts[1:]:
            path = "/api/v1/installments/" + part["installment_id"] + "/pay"
            assert c.post(path, headers=h | {"Idempotency-Key": part["installment_id"]}).status_code == 200
        assert c.get("/api/v1/wallets/me", headers=h).json()["balance"] == "0.00"
        stats = c.get(summary, headers=h).json()
        assert stats["paid_late"] == 1 and stats["paid"] == 4 and stats["next_due"] is None
        assert stats["paid_on_time"] == 3 and stats["on_time_percent"] == 75
        assert stats["paid_amount"] == "8000.00"
        assert stats["outstanding"] == "0.00"
        assert c.get("/api/v1/orders", headers=h).json()["items"][0]["status"] == "completed"
