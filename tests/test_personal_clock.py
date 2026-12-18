"""Backend contract, real SQLite transactions, synthetic accounts only."""

import sqlite3
from contextlib import closing
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from splitlab import explanations, timeline
from splitlab.api import create_app
from splitlab.migrate import CLOCK_V1, LEGACY, migrate, schema

CLOCK = "/api/v1/clock/me"
ADVANCE = CLOCK + "/advance"
STEP = {"days": 1, "version": 1}
PROFILE = {"income": "90000.00", "monthly_expenses": "35000.00",
           "existing_obligations": "10000.00"}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(explanations, "settings",
                        replace(explanations.settings, gigachat_credentials=None))


def _app(path):
    return create_app(path, auth_secret_key="a" * 48)


def _account(client, name):
    body = {"username": name, "password": "a synthetic password"}
    response = client.post("/api/v1/auth/register", json=body)
    assert response.status_code == 201
    token = client.post("/api/v1/auth/login", json=body).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _due_today(client, headers, today):
    result = client.post("/api/v1/underwriting/applications", headers=headers, json={
        "profile": PROFILE, "product_id": "headphones", "first_due_date": today,
    })
    assert result.status_code == 201
    first = result.json()["order"]["payment_plan"]["installments"][0]
    assert first["status"] == "pending" and first["due_date"] == today
    return first["installment_id"]


def test_clock_is_explicit_strict_owner_scoped_and_persistent(tmp_path):
    path = tmp_path / "clock.sqlite3"
    with TestClient(_app(path)) as client:
        assert client.get(CLOCK).status_code == 401
        assert client.post(ADVANCE, json=STEP).status_code == 401
        owner = _account(client, "clock_owner")
        other = _account(client, "clock_other")
        assert client.get("/api/v1/installments", headers=owner).status_code == 200
        assert client.post(ADVANCE, headers=owner, json=STEP).status_code == 409
        with closing(sqlite3.connect(path)) as db:
            assert schema(db, include_extensions=True)["personal_clocks_v1"] == CLOCK_V1
            assert db.execute("SELECT COUNT(*) FROM personal_clocks_v1").fetchone() == (0,)
        before = datetime.now(UTC).date()
        start = client.get(CLOCK, headers=owner).json()
        today = date.fromisoformat(start["today"])
        assert before <= today <= datetime.now(UTC).date()
        assert start == {"today": today.isoformat(), "version": 1}
        guest_date = client.get(CLOCK, headers=other).json()
        for bad in (0, 2, 8, -1, 1.0, 7.0, True, False, "1", None):
            assert client.post(ADVANCE, headers=owner, json=STEP | {"days": bad}).status_code == 422
        for extra in ({"version": True}, {"version": 0}, {"version": "1"}, {"user_id": "other"},
                      {"today": "2030-01-01"}, {"status": "paid"}):
            assert client.post(ADVANCE, headers=owner, json=STEP | extra).status_code == 422
        assert client.get(CLOCK, headers=owner).json() == start
        assert client.post(ADVANCE, headers=owner, json=STEP).json() == {
            "today": (today + timedelta(days=1)).isoformat(), "version": 2,
        }
        stale = client.post(ADVANCE, headers=owner, json=STEP)
        assert stale.status_code == 409 and stale.json()["error"]["code"] == "VERSION_CONFLICT"
        final = client.post(ADVANCE, headers=owner, json={"days": 7, "version": 2}).json()
        assert final == {"today": (today + timedelta(days=8)).isoformat(), "version": 3}
        assert client.get(CLOCK, headers=other).json() == guest_date
    with TestClient(_app(path)) as client:
        assert client.get(CLOCK, headers=owner).json() == final
        assert client.get(CLOCK, headers=other).json() == guest_date


def test_advance_commits_overdue_and_reminder_before_next_read(tmp_path):
    path = tmp_path / "advance.sqlite3"
    with TestClient(_app(path)) as client:
        owner = _account(client, "advance_owner")
        other = _account(client, "advance_other")
        today = client.get(CLOCK, headers=owner).json()["today"]
        part = _due_today(client, owner, today)
        other_part = _due_today(client, other, client.get(CLOCK, headers=other).json()["today"])
        response = client.post(ADVANCE, headers=owner, json=STEP)
        assert response.status_code == 200
        # A GET of installments would itself reconcile and could hide a missing write.
        with closing(sqlite3.connect(path)) as db:
            def status(key):
                return db.execute("SELECT status FROM installments WHERE installment_id=?",
                                  (key,)).fetchone()[0]
            assert status(part) == "overdue"
            assert status(other_part) == "pending"
            assert db.execute(
                "SELECT kind,status FROM reminders WHERE installment_id=? ORDER BY kind", (part,)
            ).fetchall() == [("overdue", "pending"), ("upcoming", "cancelled")]
        alerts = "/api/v1/reminders?status=pending"
        for _ in range(2):
            row, = client.get(alerts, headers=owner).json()["items"]
            assert row["kind"] == "overdue" and row["installment_id"] == part
            assert datetime.fromisoformat(row["scheduled_for"]).date().isoformat() == response.json()["today"]
        topup = {"amount": "8000.00", "idempotency_key": "clock-seed"}
        assert client.post("/api/v1/wallets/me/topup", headers=owner, json=topup).status_code == 201
        pay = client.post(f"/api/v1/installments/{part}/pay",
                          headers=owner | {"Idempotency-Key": "clock-late"})
        assert pay.json()["installment_status"] == "paid_late"
        assert client.get(alerts, headers=owner).json()["total"] == 0


def test_sync_failure_rolls_back_even_after_writes(tmp_path, monkeypatch):
    path = tmp_path / "rollback.sqlite3"
    with TestClient(_app(path), raise_server_exceptions=False) as client:
        owner = _account(client, "rollback_owner")
        start = client.get(CLOCK, headers=owner).json()
        _due_today(client, owner, start["today"])

        def rows():
            with closing(sqlite3.connect(path)) as db:
                return [db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
                        for table in ("personal_clocks_v1", "installments", "reminders")]

        original = timeline.sync_schedule
        reached = []

        async def fail(user_id, connection, *, now):
            await original(user_id, connection, now=now)
            assert await timeline.business_now(user_id, connection) == now
            reached.append(now)
            raise RuntimeError("synthetic reconciliation failure")

        before = rows()
        with monkeypatch.context() as patch:
            patch.setattr(timeline, "sync_schedule", fail)
            assert client.post(ADVANCE, headers=owner, json=STEP).status_code == 500
        assert len(reached) == 1
        assert rows() == before
        assert client.get(CLOCK, headers=owner).json() == start


def test_jwt_and_audit_stay_on_real_utc(tmp_path):
    path = tmp_path / "time.sqlite3"
    with TestClient(_app(path)) as client:
        owner = _account(client, "audit_owner")
        before = datetime.now(UTC)
        assert client.get(CLOCK, headers=owner).status_code == 200
        assert client.post(ADVANCE, headers=owner, json=STEP | {"days": 7}).status_code == 200
        assert client.get("/api/v1/auth/me", headers=owner).status_code == 200
        body = {"version": 1, "profile_storage_consent": True, "profile": PROFILE}
        assert client.patch("/api/v1/users/me", headers=owner, json=body).status_code == 200
        with closing(sqlite3.connect(path)) as db:
            for query in ("SELECT created_at FROM audit_log WHERE action='profile.consent.granted'",
                          "SELECT updated_at FROM personal_clocks_v1"):
                stamp = datetime.fromisoformat(db.execute(query).fetchone()[0])
                assert before <= stamp <= datetime.now(UTC)


def test_v1_requires_explicit_offline_upgrade(tmp_path):
    source = tmp_path / "legacy.sqlite3"
    core = tmp_path / "v1.sqlite3"
    upgraded = tmp_path / "candidate.sqlite3"
    with closing(sqlite3.connect(source)) as db:
        db.execute(LEGACY)
    migrate(source, core)
    with TestClient(_app(core)) as client:
        headers = _account(client, "legacy_owner")
        assert client.get("/api/v1/installments", headers=headers).status_code == 200
        assert client.get(CLOCK, headers=headers).status_code == 503
    migrate(core, upgraded, with_clock=True)
    with TestClient(_app(upgraded)) as client:
        assert client.get(CLOCK, headers=headers).json()["version"] == 1


@pytest.mark.parametrize(("start", "step", "end"), [
    ("2027-12-31", 1, "2028-01-01"),
    ("2028-02-22", 7, "2028-02-29"),
    ("2028-02-29", 1, "2028-03-01"),
    ("2029-02-28", 1, "2029-03-01"),
])
def test_calendar_http_boundaries(tmp_path, monkeypatch, start, step, end):
    from splitlab import bnpl_api

    class InitialDate(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromisoformat(start).replace(tzinfo=tz)

    with TestClient(_app(tmp_path / "calendar.sqlite3")) as client:
        owner = _account(client, "boundary_owner")
        other = _account(client, "boundary_other")
        with monkeypatch.context() as patch:
            patch.setattr(bnpl_api, "datetime", InitialDate)
            for headers in (owner, other):
                assert client.get(CLOCK, headers=headers).json() == {"today": start, "version": 1}
        command = {"version": 1, "days": step}
        assert client.post(ADVANCE, headers=owner, json=command).json() == {
            "today": end, "version": 2,
        }
        assert client.post(ADVANCE, headers=owner, json=command).status_code == 409
        assert client.get(CLOCK, headers=other).json() == {"today": start, "version": 1}


def test_miniapp_explanation_and_invalid_date(tmp_path, monkeypatch):
    from unittest.mock import Mock

    answer = "Лимит зависит от свободного остатка и истории платежей."
    complete = Mock(return_value=answer)
    monkeypatch.setattr(explanations, "settings",
                        replace(explanations.settings, gigachat_credentials="offline-test"))
    monkeypatch.setattr(explanations, "complete", complete)
    with TestClient(_app(tmp_path / "example.sqlite3")) as client:
        headers = _account(client, "explanation_owner")
        today = client.get(CLOCK, headers=headers).json()["today"]
        endpoint = "/api/v1/underwriting/applications"
        body = {"profile": PROFILE, "product_id": "headphones", "first_due_date": "2000-01-01"}
        assert client.post(endpoint, headers=headers, json=body).status_code == 422
        complete.assert_not_called()
        body["first_due_date"] = today
        headers["Idempotency-Key"] = "clock-explanation-demo"
        response = client.post(endpoint, headers=headers, json=body)
        assert response.status_code == 201
        result = response.json()
        assert result["explanation_source"] == "llm"
        assert answer.lower() in result["explanation"]
        assert "8000.00 ₽" in result["explanation"] and "10100.00 ₽" in result["explanation"]
        again = client.post(endpoint, headers=headers, json=body)
        assert again.json()["decision"] == result["decision"]
        complete.assert_called_once()
