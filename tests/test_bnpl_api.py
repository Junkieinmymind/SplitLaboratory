"""Authenticated end-to-end checks for the public BNPL v1 API."""

from __future__ import annotations

import sqlite3
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from splitlab.api import create_app
from splitlab.backup import backup, restore
from splitlab.migrate import migrate

AUTH_SECRET = "test-only-auth-secret-that-is-long-enough-1234567890"


def _login(client: TestClient, username: str) -> dict[str, str]:
    login = client.post(
        "/api/v1/auth/login",
        json={
            "username": username,
            "password": "correct horse battery staple",
        },
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _register_and_login(client: TestClient, username: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "password": "correct horse battery staple",
        },
    )
    assert response.status_code == 201, response.text
    return _login(client, username)


def test_application_replay_after_restart(tmp_path):
    db = tmp_path / "replay.sqlite3"
    path = "/api/v1/underwriting/applications"
    key = {"Idempotency-Key": "purchase-1"}
    payload = {
        "product_id": "headphones",
        "profile": {
            "income": "90000.00",
            "monthly_expenses": "35000.00",
            "existing_obligations": "10000.00",
        },
    }
    with TestClient(create_app(db, auth_secret_key=AUTH_SECRET)) as client:
        headers = _register_and_login(client, "replay_owner") | key
        first = client.post(path, headers=headers, json=payload)
        assert first.status_code == 201, first.text
        assert first.json()["order"]

    with TestClient(create_app(db, auth_secret_key=AUTH_SECRET)) as client:
        headers = _login(client, "replay_owner") | key
        retry = client.post(path, headers=headers, json=payload)
        assert retry.status_code == 201
        assert retry.json() == first.json()
        changed = payload | {"profile_storage_consent": True}
        assert client.post(path, headers=headers, json=changed).status_code == 409
        assert client.get(path, headers=headers).json()["total"] == 1
        assert client.get("/api/v1/orders", headers=headers).json()["total"] == 1
        other = _register_and_login(client, "replay_other") | key
        separate = client.post(path, headers=other, json=payload)
        assert separate.status_code == 201
        assert separate.json()["order"]["order_id"] != first.json()["order"]["order_id"]
        small = client.post("/api/simulate", json={
            "purchase_amount": 3, "first_payment_date": "2027-01-01"
        })
        assert small.status_code == 422


def test_complete_virtual_bnpl_flow_and_active_overdue_gate(tmp_path) -> None:
    database_path = tmp_path / "bnpl-api.sqlite3"
    with TestClient(create_app(database_path, auth_secret_key=AUTH_SECRET)) as client:
        headers = _register_and_login(client, "bnpl_owner")
        other_headers = _register_and_login(client, "other_owner")

        unauthenticated = client.get("/api/v1/wallets/me")
        assert unauthenticated.status_code == 401
        assert unauthenticated.json()["error"]["code"] == "UNAUTHORIZED"
        assert unauthenticated.json()["error"]["message"] == "Требуется действующая авторизация."
        assert unauthenticated.headers.get("X-Request-ID")

        catalogue = client.get("/api/v1/products", headers=headers)
        assert catalogue.status_code == 200, catalogue.text
        assert catalogue.json()["total"] == 5
        assert catalogue.json()["items"][0]["price"].endswith(".00")

        wallet = client.get("/api/v1/wallets/me", headers=headers)
        assert wallet.status_code == 200
        assert wallet.json()["balance"] == "0.00"

        missing_profile = client.get("/api/v1/underwriting/me/limit", headers=headers)
        assert missing_profile.status_code == 422
        assert missing_profile.json()["error"]["code"] == "PROFILE_REQUIRED"
        assert missing_profile.json()["error"]["message"] == (
            "Передайте синтетический профиль или сохраните его с явным согласием."
        )

        limit = client.get(
            "/api/v1/underwriting/me/limit",
            headers=headers,
            params={
                "income": "90000.00",
                "monthly_expenses": "35000.00",
                "existing_obligations": "10000.00",
            },
        )
        assert limit.status_code == 200, limit.text
        assert limit.json()["available_limit"] == "10100.00"

        topup = client.post(
            "/api/v1/wallets/me/topup",
            headers=headers,
            json={"amount": "10000.00", "idempotency_key": "wallet-credit-1"},
        )
        assert topup.status_code == 201, topup.text
        assert topup.json()["balance"] == "10000.00"
        assert topup.json()["already_processed"] is False

        repeated_topup = client.post(
            "/api/v1/wallets/me/topup",
            headers=headers,
            json={"amount": "10000.00", "idempotency_key": "wallet-credit-1"},
        )
        assert repeated_topup.status_code == 200, repeated_topup.text
        assert repeated_topup.json()["balance"] == "10000.00"
        assert repeated_topup.json()["already_processed"] is True

        application = client.post(
            "/api/v1/underwriting/applications",
            headers=headers,
            json={
                "product_id": "headphones",
                "profile": {
                    "income": "90000.00",
                    "monthly_expenses": "35000.00",
                    "existing_obligations": "10000.00",
                },
                "profile_storage_consent": False,
            },
        )
        assert application.status_code == 201, application.text
        result = application.json()
        assert result["decision"]["status"] == "approved"
        assert result["decision"]["limit"] == "10100.00"
        assert result["order"] is not None
        order_id = result["order"]["order_id"]
        plan = result["order"]["payment_plan"]
        installment_ids = [item["installment_id"] for item in plan["installments"]]
        assert len(installment_ids) == 4
        amounts = [item["amount"] for item in plan["installments"]]
        assert amounts == ["2000.00"] * 4
        assert sum(int(amount.replace(".", "")) for amount in amounts) == 800000

        # No opt-in: the transient request profile is not persisted.
        with sqlite3.connect(database_path) as connection:
            profile_count = connection.execute(
                "SELECT COUNT(*) FROM demo_profiles"
            ).fetchone()[0]
        assert profile_count == 0

        order_list = client.get("/api/v1/orders", headers=headers)
        assert order_list.status_code == 200
        assert order_list.json()["total"] == 1
        own_order = client.get(f"/api/v1/orders/{order_id}", headers=headers)
        assert own_order.status_code == 200
        foreign_order = client.get(
            f"/api/v1/orders/{order_id}",
            headers=other_headers,
        )
        assert foreign_order.status_code == 404
        assert foreign_order.json()["error"]["code"] == "NOT_FOUND"
        assert foreign_order.json()["error"]["message"] == "Запрошенный объект не найден."

        plans = client.get("/api/v1/payment-plans", headers=headers)
        assert plans.status_code == 200
        assert plans.json()["total"] == 1
        assert plans.json()["items"][0]["installments"][0]["amount"] == "2000.00"

        installments = client.get("/api/v1/installments", headers=headers)
        assert installments.status_code == 200
        assert installments.json()["total"] == 4

        payment = client.post(
            f"/api/v1/installments/{installment_ids[0]}/pay",
            headers={**headers, "Idempotency-Key": "payment-1"},
        )
        assert payment.status_code == 200, payment.text
        assert payment.json()["principal"] == "2000.00"
        assert payment.json()["wallet_balance"] == "8000.00"
        assert payment.json()["installment_status"] == "paid"

        repeated_payment = client.post(
            f"/api/v1/installments/{installment_ids[0]}/pay",
            headers={**headers, "Idempotency-Key": "payment-1"},
        )
        assert repeated_payment.status_code == 200
        assert repeated_payment.json()["already_processed"] is True
        assert repeated_payment.json()["wallet_balance"] == "8000.00"

        payment_history = client.get("/api/v1/payments", headers=headers)
        assert payment_history.status_code == 200
        assert payment_history.json()["total"] == 1

        ledger = client.get("/api/v1/wallets/me/transactions", headers=headers)
        assert ledger.status_code == 200
        assert ledger.json()["total"] == 2
        assert sum(
            int(item["amount"].replace(".", "")) for item in ledger.json()["items"]
        ) == 800000

        # Simulate a trusted backend C5 status transition. There is no public
        # endpoint that lets a client mark an installment overdue.
        with sqlite3.connect(database_path) as connection:
            connection.execute(
                "UPDATE installments SET status = 'overdue' WHERE installment_id = ?",
                (installment_ids[1],),
            )
            connection.commit()

        blocked = client.post(
            "/api/v1/underwriting/applications",
            headers=headers,
            json={
                "product_id": "books",
                "profile": {
                    "income": "90000.00",
                    "monthly_expenses": "35000.00",
                    "existing_obligations": "10000.00",
                },
            },
        )
        assert blocked.status_code == 201, blocked.text
        blocked_result = blocked.json()
        assert blocked_result["decision"]["status"] == "rejected"
        assert blocked_result["decision"]["reason_code"] == "OVERDUE_ACTIVE"
        assert blocked_result["order"] is None

        own_reminders = client.get("/api/v1/reminders", headers=headers)
        assert own_reminders.status_code == 200
        assert own_reminders.json()["total"] == 1
        assert own_reminders.json()["items"][0]["kind"] == "overdue"


def test_money_boundary_rejects_json_numbers_and_supports_fractional_risk_inputs(tmp_path) -> None:
    with TestClient(create_app(tmp_path / "money-boundary.sqlite3", auth_secret_key=AUTH_SECRET)) as client:
        headers = _register_and_login(client, "money_owner")

        numeric_topup = client.post(
            "/api/v1/wallets/me/topup",
            headers=headers,
            json={"amount": 1000.00, "idempotency_key": "numeric-not-allowed"},
        )
        assert numeric_topup.status_code == 422
        assert numeric_topup.json()["error"]["code"] == "VALIDATION_ERROR"
        assert numeric_topup.json()["error"]["message"] == (
            "Запрос не прошёл проверку формата и ограничений."
        )

        fractional_profile = client.get(
            "/api/v1/underwriting/me/limit",
            headers=headers,
            params={
                "income": "90000.50",
                "monthly_expenses": "35000.00",
                "existing_obligations": "10000.00",
            },
        )
        assert fractional_profile.status_code == 200, fractional_profile.text
        assert fractional_profile.json()["available_limit"] == "10100.00"

        exceeded = client.post(
            "/api/v1/wallets/me/topup",
            headers=headers,
            json={"amount": "100001.00", "idempotency_key": "too-large"},
        )
        assert exceeded.status_code == 422
        assert exceeded.json()["error"]["code"] == "TOPUP_LIMIT_EXCEEDED"


def test_application_reasons_expose_money_strings_not_internal_minor_units(tmp_path) -> None:
    with TestClient(create_app(tmp_path / "reason-dto.sqlite3", auth_secret_key=AUTH_SECRET)) as client:
        headers = _register_and_login(client, "reason_owner")
        response = client.post(
            "/api/v1/underwriting/applications",
            headers=headers,
            json={
                "product_id": "headphones",
                "profile": {
                    "income": "90000.50",
                    "monthly_expenses": "35000.00",
                    "existing_obligations": "10000.00",
                },
            },
        )
        assert response.status_code == 201, response.text
        reason = response.json()["reasons"][0]
        assert reason["params"]["price"] == "8000.00"
        assert reason["params"]["limit"] == "10100.00"
        assert "price_minor" not in reason["params"]
        assert "limit_minor" not in reason["params"]



@pytest.mark.parametrize("recovery", ["restart", "restore", "migrate"])
def test_authenticated_bnpl_wallet_orders_and_payments_survive_restart(tmp_path, recovery) -> None:
    database_path = tmp_path / "bnpl-restart.sqlite3"
    payment_key = "restart-payment-idempotency"
    topup_key = "restart-topup-idempotency"

    with TestClient(create_app(database_path, auth_secret_key=AUTH_SECRET)) as client:
        headers = _register_and_login(client, "restart_owner")

        topup = client.post(
            "/api/v1/wallets/me/topup",
            headers=headers,
            json={"amount": "8000.00", "idempotency_key": topup_key},
        )
        assert topup.status_code == 201, topup.text
        assert topup.json()["balance"] == "8000.00"

        application = client.post(
            "/api/v1/underwriting/applications",
            headers=headers,
            json={
                "product_id": "headphones",
                "profile": {
                    "income": "90000.00",
                    "monthly_expenses": "35000.00",
                    "existing_obligations": "10000.00",
                },
                "profile_storage_consent": False,
            },
        )
        assert application.status_code == 201, application.text
        result = application.json()
        assert result["decision"]["status"] == "approved"
        installments = result["order"]["payment_plan"]["installments"]
        assert len(installments) == 4
        installment_id = installments[0]["installment_id"]

        payment = client.post(
            f"/api/v1/installments/{installment_id}/pay",
            headers={**headers, "Idempotency-Key": payment_key},
        )
        assert payment.status_code == 200, payment.text
        assert payment.json()["wallet_balance"] == "6000.00"

        if recovery != "restart":
            snapshot = tmp_path / "snapshot.sqlite3"
            digest = backup(database_path, snapshot)
            database_path = tmp_path / "restored.sqlite3"
            if recovery == "migrate":
                migrate(snapshot, database_path)
                with closing(sqlite3.connect(database_path)) as db:
                    assert db.execute("PRAGMA user_version").fetchone() == (1,)
            else:
                restore(snapshot, database_path, digest)

    # A new FastAPI lifespan and ORM connection must read the persisted state.
    with TestClient(create_app(database_path, auth_secret_key=AUTH_SECRET)) as restarted:
        headers = _login(restarted, "restart_owner")

        wallet = restarted.get("/api/v1/wallets/me", headers=headers)
        assert wallet.status_code == 200
        assert wallet.json()["balance"] == "6000.00"

        repeated_topup = restarted.post(
            "/api/v1/wallets/me/topup",
            headers=headers,
            json={"amount": "8000.00", "idempotency_key": topup_key},
        )
        assert repeated_topup.status_code == 200, repeated_topup.text
        assert repeated_topup.json()["already_processed"] is True
        assert repeated_topup.json()["balance"] == "6000.00"

        orders = restarted.get("/api/v1/orders", headers=headers)
        assert orders.status_code == 200
        assert orders.json()["total"] == 1

        installments = restarted.get("/api/v1/installments", headers=headers)
        assert installments.status_code == 200
        assert installments.json()["total"] == 4
        statuses = [item["status"] for item in installments.json()["items"]]
        assert statuses.count("paid") == 1
        assert statuses.count("pending") == 3

        payments = restarted.get("/api/v1/payments", headers=headers)
        assert payments.status_code == 200
        assert payments.json()["total"] == 1

        ledger = restarted.get("/api/v1/wallets/me/transactions", headers=headers)
        assert ledger.status_code == 200
        assert ledger.json()["total"] == 2
        ledger_total = sum(
            int(item["amount"].replace(".", "")) for item in ledger.json()["items"]
        )
        assert ledger_total == 600000

        repeated_payment = restarted.post(
            f"/api/v1/installments/{installments.json()['items'][0]['installment_id']}/pay",
            headers={**headers, "Idempotency-Key": payment_key},
        )
        assert repeated_payment.status_code == 200, repeated_payment.text
        assert repeated_payment.json()["already_processed"] is True
        assert repeated_payment.json()["wallet_balance"] == "6000.00"

        reminders = restarted.get("/api/v1/reminders", headers=headers)
        assert reminders.status_code == 200
        assert reminders.json()["total"] == 0


def test_wallet_equal_timestamps_filter_and_pagination(tmp_path):
    db = tmp_path / "ledger.sqlite3"
    path = "/api/v1/wallets/me"
    with TestClient(create_app(db, auth_secret_key=AUTH_SECRET)) as client:
        owner = _register_and_login(client, "ledger_owner")
        other = _register_and_login(client, "ledger_guest")
        ids = []
        for i in range(22):
            response = client.post(path + "/topup", headers=owner if i < 21 else other,
                                   json={"amount": "1.01", "idempotency_key": f"entry-{i}"})
            assert response.status_code == 201
            ids.append(response.json()["transaction"]["tx_id"])
        with sqlite3.connect(db) as connection:
            connection.execute("UPDATE wallet_transactions SET created_at='2026-01-01 10:00:00+00:00'")

        def page(number, headers=owner, kind="topup"):
            response = client.get(path + "/transactions", headers=headers,
                                  params={"page": number, "page_size": 20, "kind": kind})
            assert response.status_code == 200
            return response.json()

        first, second = page(1), page(2)
        assert first["total"] == second["total"] == 21
        assert len(first["items"]) == 20 and len(second["items"]) == 1
        assert [x["tx_id"] for x in first["items"] + second["items"]] == sorted(ids[:21], reverse=True)
        assert page(1) == first
        assert page(1, other)["items"][0]["tx_id"] == ids[-1]
        assert page(1, kind="payment")["total"] == 0


def test_bad_wallet_requests_have_no_effect(tmp_path):
    with TestClient(create_app(tmp_path / "invalid.sqlite3", auth_secret_key=AUTH_SECRET)) as c:
        h = _register_and_login(c, "invalid_demo")
        wallet = "/api/v1/wallets/me"
        for amount, key in [("0.00", "zero-sum"), ("1.00", "   ")]:
            reply = c.post(wallet + "/topup", headers=h, json={"amount": amount, "idempotency_key": key})
            assert reply.status_code == 422
        assert c.post("/api/v1/installments/none/pay", headers=h | {"Idempotency-Key": " "}).status_code == 422
        assert c.get(wallet + "/transactions", headers=h).json()["total"] == 0


def test_cancelled_order_cannot_charge_block_or_notify(tmp_path):
    from datetime import UTC, datetime

    db = tmp_path / "cancelled.sqlite3"
    with TestClient(create_app(db, auth_secret_key=AUTH_SECRET)) as c:
        h = _register_and_login(c, "cancel_demo")
        profile = {"income": "90000.00", "monthly_expenses": "35000.00", "existing_obligations": "0.00"}
        response = c.post("/api/v1/underwriting/applications", headers=h, json={
            "profile": profile, "product_id": "headphones", "first_due_date": datetime.now(UTC).date().isoformat()
        })
        assert response.status_code == 201
        path = "/api/v1/installments"
        first = c.get(path, headers=h).json()["items"][0]["installment_id"]
        alerts = "/api/v1/reminders?status=pending"
        assert c.get(alerts, headers=h).json()["total"] == 1
        with sqlite3.connect(db) as connection:
            connection.execute("UPDATE orders SET status='cancelled'")
            connection.execute("UPDATE installments SET status='overdue' WHERE installment_id=?", (first,))
        assert c.get(alerts, headers=h).json()["total"] == 0
        assert c.get(path, headers=h).json()["total"] == 0
        quote = c.post("/api/v1/underwriting/me/limit", headers=h, json=profile)
        assert quote.json()["blocked_by_overdue"] is False
        reply = c.post(f"{path}/{first}/pay", headers=h | {"Idempotency-Key": "cancelled-plan"})
        assert reply.status_code == 409
        assert reply.json()["error"]["code"] == "INSTALLMENT_NOT_PAYABLE"
