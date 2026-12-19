"""Coverage for user-owned products, editable intervals, deletion and archive UI."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from splitlab.api import create_app

AUTH_SECRET = "test-only-auth-secret-that-is-long-enough-1234567890"
PROFILE = {
    "income": "90000.00",
    "monthly_expenses": "35000.00",
    "existing_obligations": "10000.00",
}


def _register_and_login(client: TestClient, username: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "password": "correct horse battery staple",
        },
    )
    assert response.status_code == 201, response.text
    login = client.post(
        "/api/v1/auth/login",
        json={
            "username": username,
            "password": "correct horse battery staple",
        },
    )
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_custom_product_is_private_and_can_back_an_application(tmp_path) -> None:
    db = tmp_path / "custom-product.sqlite3"
    with TestClient(create_app(db, auth_secret_key=AUTH_SECRET)) as client:
        owner = _register_and_login(client, "custom_owner")
        guest = _register_and_login(client, "custom_guest")

        payload = {"name": "  Учебный набор  ", "price": "6500.00"}
        created = client.post("/api/v1/products/custom", headers=owner, json=payload)
        assert created.status_code == 201, created.text
        product = created.json()
        assert product["name"] == "Учебный набор"
        assert product["price"] == "6500.00"
        assert product["is_active"] is False
        assert product["category"] == "Свои товары"

        repeated = client.post("/api/v1/products/custom", headers=owner, json=payload)
        assert repeated.status_code == 200, repeated.text
        assert repeated.json()["product_id"] == product["product_id"]

        owner_list = client.get("/api/v1/products/custom", headers=owner)
        assert owner_list.status_code == 200
        assert [item["product_id"] for item in owner_list.json()["items"]] == [
            product["product_id"]
        ]
        guest_list = client.get("/api/v1/products/custom", headers=guest)
        assert guest_list.status_code == 200
        assert guest_list.json()["items"] == []

        catalogue = client.get("/api/v1/products", headers=owner, params={"page_size": 100})
        assert catalogue.status_code == 200
        assert product["product_id"] not in {
            item["product_id"] for item in catalogue.json()["items"]
        }
        assert client.get(
            f"/api/v1/products/{product['product_id']}", headers=owner
        ).status_code == 404

        applied = client.post(
            "/api/v1/underwriting/applications",
            headers=owner,
            json={"product_id": product["product_id"], "profile": PROFILE},
        )
        assert applied.status_code == 201, applied.text
        result = applied.json()
        assert result["decision"]["status"] == "approved"
        assert result["product"]["name"] == "Учебный набор"
        assert result["product"]["price"] == "6500.00"
        assert result["order"]["total"] == "6500.00"
        assert len(result["order"]["payment_plan"]["installments"]) == 4

        foreign = client.post(
            "/api/v1/underwriting/applications",
            headers=guest,
            json={"product_id": product["product_id"], "profile": PROFILE},
        )
        assert foreign.status_code == 404
        assert foreign.json()["error"]["code"] == "NOT_FOUND"

        too_small = client.post(
            "/api/v1/products/custom",
            headers=owner,
            json={"name": "Копейка", "price": "0.01"},
        )
        assert too_small.status_code == 422
        assert too_small.json()["error"]["code"] == "AMOUNT_TOO_SMALL"
        blank = client.post(
            "/api/v1/products/custom",
            headers=owner,
            json={"name": "   ", "price": "100.00"},
        )
        assert blank.status_code == 422
        for index in range(19):
            extra = client.post(
                "/api/v1/products/custom",
                headers=owner,
                json={"name": f"Свой товар {index}", "price": "100.00"},
            )
            assert extra.status_code == 201, extra.text
        limit = client.post(
            "/api/v1/products/custom",
            headers=owner,
            json={"name": "Сверх лимита", "price": "100.00"},
        )
        assert limit.status_code == 409
        assert limit.json()["error"]["code"] == "CUSTOM_PRODUCT_LIMIT"
        assert limit.json()["error"]["message"] == "Достигнут лимит собственных товаров."


def test_payment_interval_edit_reschedules_only_unpaid_installments(tmp_path) -> None:
    db = tmp_path / "interval.sqlite3"
    with TestClient(create_app(db, auth_secret_key=AUTH_SECRET)) as client:
        headers = _register_and_login(client, "interval_owner")
        first_due = datetime.now(UTC).date() + timedelta(days=3)
        created = client.post(
            "/api/v1/underwriting/applications",
            headers=headers,
            json={
                "product_id": "headphones",
                "profile": PROFILE,
                "first_due_date": first_due.isoformat(),
            },
        )
        assert created.status_code == 201, created.text
        bundle = created.json()
        order_id = bundle["order"]["order_id"]
        plan = bundle["order"]["payment_plan"]
        plan_id = plan["plan_id"]
        assert plan["interval_days"] == 7
        original_due_dates = [item["due_date"] for item in plan["installments"]]
        assert original_due_dates == [
            (first_due + timedelta(days=7 * offset)).isoformat() for offset in range(4)
        ]

        updated = client.patch(
            f"/api/v1/payment-plans/{plan_id}/interval",
            headers=headers,
            json={"interval_days": 14, "version": plan["version"]},
        )
        assert updated.status_code == 200, updated.text
        updated_plan = updated.json()
        assert updated_plan["interval_days"] == 14
        assert updated_plan["version"] == plan["version"] + 1
        expected = [
            (first_due + timedelta(days=14 * offset)).isoformat() for offset in range(4)
        ]
        assert [item["due_date"] for item in updated_plan["installments"]] == expected

        detail = client.get(f"/api/v1/payment-plans/{plan_id}", headers=headers)
        assert detail.status_code == 200
        assert detail.json()["interval_days"] == 14
        assert detail.json()["version"] == updated_plan["version"]
        order_detail = client.get(f"/api/v1/orders/{order_id}", headers=headers)
        assert order_detail.status_code == 200
        assert order_detail.json()["payment_plan"]["interval_days"] == 14
        assert order_detail.json()["payment_plan"]["version"] == updated_plan["version"]

        stale = client.patch(
            f"/api/v1/payment-plans/{plan_id}/interval",
            headers=headers,
            json={"interval_days": 10, "version": plan["version"]},
        )
        assert stale.status_code == 409
        assert stale.json()["error"]["code"] == "VERSION_CONFLICT"
        for invalid in (0, 366):
            rejected = client.patch(
                f"/api/v1/payment-plans/{plan_id}/interval",
                headers=headers,
                json={"interval_days": invalid, "version": updated_plan["version"]},
            )
            assert rejected.status_code == 422

        topup = client.post(
            "/api/v1/wallets/me/topup",
            headers=headers,
            json={"amount": "8000.00", "idempotency_key": "interval-topup"},
        )
        assert topup.status_code == 201, topup.text
        first_installment = updated_plan["installments"][0]
        paid = client.post(
            f"/api/v1/installments/{first_installment['installment_id']}/pay",
            headers=headers | {"Idempotency-Key": "interval-pay"},
        )
        assert paid.status_code == 200, paid.text

        after_payment = client.patch(
            f"/api/v1/payment-plans/{plan_id}/interval",
            headers=headers,
            json={"interval_days": 10, "version": updated_plan["version"]},
        )
        assert after_payment.status_code == 200, after_payment.text
        shifted = after_payment.json()
        assert shifted["interval_days"] == 10
        due_dates = [item["due_date"] for item in shifted["installments"]]
        assert due_dates[0] == expected[0]
        assert due_dates[1:] == [
            (first_due + timedelta(days=10 * offset)).isoformat()
            for offset in range(1, 4)
        ]
        assert [item["status"] for item in shifted["installments"]] == [
            "paid",
            "pending",
            "pending",
            "pending",
        ]


def test_interval_edit_recreates_cancelled_upcoming_reminder(tmp_path) -> None:
    db = tmp_path / "interval-reminders.sqlite3"
    with TestClient(create_app(db, auth_secret_key=AUTH_SECRET)) as client:
        headers = _register_and_login(client, "interval_reminder_owner")
        today = client.get("/api/v1/clock/me", headers=headers).json()["today"]
        created = client.post(
            "/api/v1/underwriting/applications",
            headers=headers,
            json={
                "product_id": "headphones",
                "profile": PROFILE,
                "first_due_date": today,
            },
        )
        assert created.status_code == 201, created.text
        plan = created.json()["order"]["payment_plan"]
        first_id, second_id = [
            item["installment_id"] for item in plan["installments"][:2]
        ]
        alerts = "/api/v1/reminders?status=pending"

        def pending_kinds():
            response = client.get(alerts, headers=headers)
            assert response.status_code == 200, response.text
            return [
                (row["installment_id"], row["kind"])
                for row in response.json()["items"]
            ]

        assert pending_kinds() == [(first_id, "upcoming")]
        topup = client.post(
            "/api/v1/wallets/me/topup",
            headers=headers,
            json={"amount": "8000.00", "idempotency_key": "interval-reminder-topup"},
        )
        assert topup.status_code == 201, topup.text
        paid = client.post(
            f"/api/v1/installments/{first_id}/pay",
            headers=headers | {"Idempotency-Key": "interval-reminder-pay"},
        )
        assert paid.status_code == 200, paid.text
        assert pending_kinds() == []
        for days, version in ((7, 1), (1, 2)):
            advanced = client.post(
                "/api/v1/clock/me/advance",
                headers=headers,
                json={"days": days, "version": version},
            )
            assert advanced.status_code == 200, advanced.text
        assert pending_kinds() == [(second_id, "overdue")]

        rescheduled = client.patch(
            f"/api/v1/payment-plans/{plan['plan_id']}/interval",
            headers=headers,
            json={"interval_days": 10, "version": plan["version"]},
        )
        assert rescheduled.status_code == 200, rescheduled.text
        second = rescheduled.json()["installments"][1]
        assert second["status"] == "pending"
        assert second["due_date"] == (
            datetime.fromisoformat(today) + timedelta(days=10)
        ).date().isoformat()
        # The installment is back inside the two-day upcoming window, so a
        # fresh reminder must replace the cancelled one from the overdue state.
        assert pending_kinds() == [(second_id, "upcoming")]


def test_interval_edit_after_out_of_order_payments_stays_chronological(
    tmp_path,
) -> None:
    db = tmp_path / "out-of-order.sqlite3"
    with TestClient(create_app(db, auth_secret_key=AUTH_SECRET)) as client:
        headers = _register_and_login(client, "out_of_order_owner")
        today = client.get("/api/v1/clock/me", headers=headers).json()["today"]
        created = client.post(
            "/api/v1/underwriting/applications",
            headers=headers,
            json={
                "product_id": "headphones",
                "profile": PROFILE,
                "first_due_date": today,
            },
        )
        assert created.status_code == 201, created.text
        plan = created.json()["order"]["payment_plan"]
        topup = client.post(
            "/api/v1/wallets/me/topup",
            headers=headers,
            json={"amount": "8000.00", "idempotency_key": "out-of-order-topup"},
        )
        assert topup.status_code == 201, topup.text

        second_id = plan["installments"][1]["installment_id"]
        paid_second = client.post(
            f"/api/v1/installments/{second_id}/pay",
            headers=headers | {"Idempotency-Key": "out-of-order-second"},
        )
        assert paid_second.status_code == 200, paid_second.text
        first_edit = client.patch(
            f"/api/v1/payment-plans/{plan['plan_id']}/interval",
            headers=headers,
            json={"interval_days": 10, "version": plan["version"]},
        )
        assert first_edit.status_code == 200, first_edit.text
        assert first_edit.json()["interval_days"] == 10

        first_id = first_edit.json()["installments"][0]["installment_id"]
        paid_first = client.post(
            f"/api/v1/installments/{first_id}/pay",
            headers=headers | {"Idempotency-Key": "out-of-order-first"},
        )
        assert paid_first.status_code == 200, paid_first.text
        second_edit = client.patch(
            f"/api/v1/payment-plans/{plan['plan_id']}/interval",
            headers=headers,
            json={"interval_days": 1, "version": first_edit.json()["version"]},
        )
        assert second_edit.status_code == 200, second_edit.text
        result = second_edit.json()
        assert result["interval_days"] == 1
        due_dates = [item["due_date"] for item in result["installments"]]
        paid_due = max(due_dates[:2])
        assert due_dates[:2] == [
            (datetime.fromisoformat(today) + timedelta(days=17)).date().isoformat(),
            (datetime.fromisoformat(today) + timedelta(days=7)).date().isoformat(),
        ]
        assert due_dates[2:] == [
            (datetime.fromisoformat(paid_due) + timedelta(days=1)).date().isoformat(),
            (datetime.fromisoformat(paid_due) + timedelta(days=2)).date().isoformat(),
        ]
        detail = client.get(
            f"/api/v1/payment-plans/{plan['plan_id']}", headers=headers
        )
        assert detail.status_code == 200
        assert detail.json()["interval_days"] == 1


def test_application_delete_rules_and_idempotency_replay(tmp_path) -> None:
    db = tmp_path / "delete.sqlite3"
    with TestClient(create_app(db, auth_secret_key=AUTH_SECRET)) as client:
        owner = _register_and_login(client, "delete_owner")
        guest = _register_and_login(client, "delete_guest")

        rejected_payload = {"product_id": "monitor", "profile": PROFILE}
        rejected_key = {"Idempotency-Key": "delete-rejected"}
        rejected = client.post(
            "/api/v1/underwriting/applications",
            headers=owner | rejected_key,
            json=rejected_payload,
        )
        assert rejected.status_code == 201, rejected.text
        rejected_bundle = rejected.json()
        assert rejected_bundle["decision"]["status"] == "rejected"
        rejected_id = rejected_bundle["application"]["application_id"]

        foreign_delete = client.delete(
            f"/api/v1/underwriting/applications/{rejected_id}", headers=guest
        )
        assert foreign_delete.status_code == 404
        deleted = client.delete(
            f"/api/v1/underwriting/applications/{rejected_id}", headers=owner
        )
        assert deleted.status_code == 200, deleted.text
        assert deleted.json() == {"deleted": True, "application_id": rejected_id}
        assert client.get(
            f"/api/v1/underwriting/applications/{rejected_id}", headers=owner
        ).status_code == 404

        replayed = client.post(
            "/api/v1/underwriting/applications",
            headers=owner | rejected_key,
            json=rejected_payload,
        )
        assert replayed.status_code == 201, replayed.text
        assert replayed.json()["application"]["application_id"] != rejected_id
        assert client.delete(
            f"/api/v1/underwriting/applications/"
            f"{replayed.json()['application']['application_id']}",
            headers=owner,
        ).status_code == 200

        approved = client.post(
            "/api/v1/underwriting/applications",
            headers=owner,
            json={"product_id": "headphones", "profile": PROFILE},
        )
        assert approved.status_code == 201, approved.text
        bundle = approved.json()
        application_id = bundle["application"]["application_id"]
        order_id = bundle["order"]["order_id"]
        plan_id = bundle["order"]["payment_plan"]["plan_id"]
        installment_id = bundle["order"]["payment_plan"]["installments"][0][
            "installment_id"
        ]
        removed = client.delete(
            f"/api/v1/underwriting/applications/{application_id}", headers=owner
        )
        assert removed.status_code == 200, removed.text
        assert client.get(
            f"/api/v1/underwriting/applications/{application_id}", headers=owner
        ).status_code == 404
        assert client.get(f"/api/v1/orders/{order_id}", headers=owner).status_code == 404
        assert client.get(
            f"/api/v1/payment-plans/{plan_id}", headers=owner
        ).status_code == 404
        assert client.get("/api/v1/installments", headers=owner).json()["total"] == 0
        assert client.get("/api/v1/reminders", headers=owner).json()["total"] == 0

        paid_application = client.post(
            "/api/v1/underwriting/applications",
            headers=owner,
            json={"product_id": "headphones", "profile": PROFILE},
        )
        assert paid_application.status_code == 201, paid_application.text
        paid_bundle = paid_application.json()
        paid_application_id = paid_bundle["application"]["application_id"]
        paid_installment_id = paid_bundle["order"]["payment_plan"]["installments"][0][
            "installment_id"
        ]
        topup = client.post(
            "/api/v1/wallets/me/topup",
            headers=owner,
            json={"amount": "8000.00", "idempotency_key": "delete-topup"},
        )
        assert topup.status_code == 201, topup.text
        paid = client.post(
            f"/api/v1/installments/{paid_installment_id}/pay",
            headers=owner | {"Idempotency-Key": "delete-pay"},
        )
        assert paid.status_code == 200, paid.text
        blocked = client.delete(
            f"/api/v1/underwriting/applications/{paid_application_id}",
            headers=owner,
        )
        assert blocked.status_code == 409
        assert blocked.json()["error"]["code"] == "APPLICATION_HAS_PAYMENTS"
        assert blocked.json()["error"]["message"] == (
            "Нельзя удалить заявку с оплаченными платежами."
        )
        assert client.get(
            f"/api/v1/underwriting/applications/{paid_application_id}", headers=owner
        ).status_code == 200
        assert installment_id  # keep the original id referenced for clarity


def test_payment_plan_error_codes_are_localized(tmp_path) -> None:
    db = tmp_path / "plan-errors.sqlite3"
    with TestClient(create_app(db, auth_secret_key=AUTH_SECRET)) as client:
        owner = _register_and_login(client, "plan_error_owner")
        guest = _register_and_login(client, "plan_error_guest")
        first = client.post(
            "/api/v1/underwriting/applications",
            headers=owner,
            json={"product_id": "headphones", "profile": PROFILE},
        )
        second = client.post(
            "/api/v1/underwriting/applications",
            headers=guest,
            json={"product_id": "keyboard", "profile": PROFILE},
        )
        assert first.status_code == 201, first.text
        assert second.status_code == 201, second.text
        first_plan = first.json()["order"]["payment_plan"]
        second_plan = second.json()["order"]["payment_plan"]
        with closing(sqlite3.connect(db)) as connection:
            connection.execute(
                "UPDATE payment_plans SET status='completed' WHERE plan_id=?",
                (first_plan["plan_id"],),
            )
            connection.execute(
                "DELETE FROM installments WHERE plan_id=?",
                (second_plan["plan_id"],),
            )
            connection.commit()

        completed = client.patch(
            f"/api/v1/payment-plans/{first_plan['plan_id']}/interval",
            headers=owner,
            json={"interval_days": 14, "version": first_plan["version"]},
        )
        assert completed.status_code == 409
        assert completed.json()["error"]["code"] == "PLAN_NOT_ACTIVE"
        assert completed.json()["error"]["message"] == (
            "График платежей неактивен или уже завершён."
        )
        broken = client.patch(
            f"/api/v1/payment-plans/{second_plan['plan_id']}/interval",
            headers=guest,
            json={"interval_days": 14, "version": second_plan["version"]},
        )
        assert broken.status_code == 409
        assert broken.json()["error"]["code"] == "INVALID_PAYMENT_PLAN"
        assert broken.json()["error"]["message"] == (
            "У графика платежей нет платежей для изменения."
        )


def test_user_control_frontend_contract(tmp_path) -> None:
    with TestClient(create_app(tmp_path / "controls-ui.sqlite3")) as client:
        page = client.get("/")
        script = client.get("/static/app.js")
        styles = client.get("/static/styles.css")
    assert page.status_code == 200
    assert 'id="custom-product-form"' in page.text
    assert 'id="custom-product-panel"' in page.text
    assert script.status_code == 200
    assert 'request("/products/custom"' in script.text
    assert "changePlanInterval" in script.text
    assert 'method: "PATCH"' in script.text
    assert 'method: "DELETE"' in script.text
    assert "Архив оплаченных" in script.text
    assert "Удалить заявку" in script.text
    assert styles.status_code == 200
    assert ".installment-archive" in styles.text
    assert ".order-controls" in styles.text
    assert ".custom-product-form" in styles.text
