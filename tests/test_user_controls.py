"""Coverage for user-owned products, editable intervals, deletion and archive UI."""

from __future__ import annotations

import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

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

    snapshot = tmp_path / "offline.db"
    with closing(sqlite3.connect(db)) as source, closing(sqlite3.connect(snapshot)) as dest:
        source.backup(dest)
    script = Path(__file__).resolve().parents[1] / "scripts" / "check_schedule.py"
    result = subprocess.run([sys.executable, script, snapshot], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout
    assert result.stdout.strip() == "orders=1 errors=0"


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
        assert client.get(
            f"/api/v1/underwriting/applications/{paid_application_id}", headers=owner
        ).status_code == 200
        assert installment_id  # keep the original id referenced for clarity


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


def test_overdue_cannot_be_erased_or_postponed(tmp_path):
    with TestClient(create_app(tmp_path / "overdue.db", auth_secret_key=AUTH_SECRET)) as client:
        headers = _register_and_login(client, "overdue_owner")
        clock = client.get("/api/v1/clock/me", headers=headers).json()
        bundle = client.post(
            "/api/v1/underwriting/applications", headers=headers,
            json={"product_id": "headphones", "profile": PROFILE, "first_due_date": clock["today"]},
        ).json()
        plan = bundle["order"]["payment_plan"]
        advance = client.post("/api/v1/clock/me/advance", headers=headers,
                              json={"days": 1, "version": clock["version"]})
        assert advance.status_code == 200
        change = client.patch(
            f"/api/v1/payment-plans/{plan['plan_id']}/interval", headers=headers,
            json={"interval_days": 14, "version": plan["version"]},
        )
        assert change.status_code == 409
        removal = client.delete(
            f"/api/v1/underwriting/applications/{bundle['application']['application_id']}",
            headers=headers,
        )
        assert removal.status_code == 409
        quote = client.post("/api/v1/underwriting/me/limit", headers=headers, json=PROFILE)
        assert quote.json()["blocked_by_overdue"]


def test_completed_plan_keeps_last_edited_interval(tmp_path):
    with TestClient(create_app(tmp_path / "archive.db", auth_secret_key=AUTH_SECRET)) as client:
        headers = _register_and_login(client, "archive_owner")
        root = "/api/v1/"
        plan = client.post(root + "underwriting/applications", headers=headers, json={
            "product_id": "headphones", "profile": PROFILE,
        }).json()["order"]["payment_plan"]
        path = root + "payment-plans/" + plan["plan_id"]
        client.post(root + "wallets/me/topup", headers=headers, json={
            "amount": "8000.00", "idempotency_key": "archive-topup",
        }).raise_for_status()
        for i, item in enumerate(plan["installments"]):
            if i == 2:
                edited = client.patch(path + "/interval", headers=headers, json={
                    "interval_days": 14, "version": plan["version"],
                }).json()
                assert edited["interval_days"] == 14
            client.post(root + f"installments/{item['installment_id']}/pay",
                        headers=headers | {"Idempotency-Key": f"archive-{i}"}).raise_for_status()
        detail = client.get(path, headers=headers).json()
        assert detail["status"] == "completed"
        assert detail["interval_days"] == 14
        assert client.get(root + "payment-plans", headers=headers).json()["items"] == [detail]
        assert client.get(root + "orders", headers=headers).json()["items"][0]["payment_plan"]["interval_days"] == 14


def test_history_queries_are_batched_and_match_detail(tmp_path, monkeypatch):
    from tortoise.backends.sqlite.client import SqliteClient

    queries = []
    original = SqliteClient.execute_query

    async def record(self, query, *args, **kwargs):
        if query.startswith("SELECT"):
            queries.append(query)
        return await original(self, query, *args, **kwargs)

    monkeypatch.setattr(SqliteClient, "execute_query", record)
    with TestClient(create_app(tmp_path / "history.db", auth_secret_key=AUTH_SECRET)) as client:
        headers = _register_and_login(client, "history_owner")
        for product in ("headphones", "monitor", "headphones", "headphones"):
            client.post("/api/v1/underwriting/applications", headers=headers,
                        json={"product_id": product, "profile": PROFILE}).raise_for_status()
        for route, key in (("orders", "order_id"), ("payment-plans", "plan_id"),
                           ("underwriting/applications", "application")):
            path = "/api/v1/" + route
            queries.clear()
            first = client.get(path, params={"page_size": 1}, headers=headers).json()["items"]
            one = len(queries)
            queries.clear()
            rows = client.get(path, headers=headers).json()["items"]
            assert len(rows) >= 3 and rows[:1] == first
            assert 0 < len(queries) <= one
            for row in rows:
                identifier = row[key]["application_id"] if key == "application" else row[key]
                assert row == client.get(path + "/" + identifier, headers=headers).json()


def test_effective_plan_interval_uses_latest_paid_due_date() -> None:
    from types import SimpleNamespace

    from splitlab.bnpl import effective_plan_interval

    plan = SimpleNamespace(interval_days=7, first_due_date=date(2026, 1, 1))
    installments = [
        SimpleNamespace(sequence_no=1, status="paid", due_date=date(2026, 1, 18)),
        SimpleNamespace(sequence_no=2, status="paid_late", due_date=date(2026, 1, 8)),
        SimpleNamespace(sequence_no=3, status="pending", due_date=date(2026, 1, 28)),
        SimpleNamespace(sequence_no=4, status="pending", due_date=date(2026, 2, 7)),
    ]
    assert effective_plan_interval(plan, installments) == 10


def test_interval_edit_uses_latest_paid_due_date_for_legacy_schedule(tmp_path) -> None:
    db = tmp_path / "legacy-schedule.sqlite3"
    with TestClient(create_app(db, auth_secret_key=AUTH_SECRET)) as client:
        headers = _register_and_login(client, "legacy_schedule_owner")
        clock = client.get("/api/v1/clock/me", headers=headers).json()
        first_due = date.fromisoformat(clock["today"])
        created = client.post(
            "/api/v1/underwriting/applications",
            headers=headers,
            json={
                "product_id": "headphones",
                "profile": PROFILE,
                "first_due_date": clock["today"],
            },
        )
        assert created.status_code == 201, created.text
        plan = created.json()["order"]["payment_plan"]
        # Simulate a schedule edited before PAYMENT_ORDER was enforced: the
        # paid prefix is in sequence order, but its due dates are not monotonic.
        due_dates = [first_due + timedelta(days=delta) for delta in (17, 7, 27, 37)]
        with closing(sqlite3.connect(db)) as connection:
            for item, due, status in zip(
                plan["installments"], due_dates, ("paid", "paid_late", "pending", "pending")
            ):
                connection.execute(
                    "UPDATE installments SET status=?, due_date=? WHERE installment_id=?",
                    (status, due.isoformat(), item["installment_id"]),
                )
            connection.commit()
        updated = client.patch(
            f"/api/v1/payment-plans/{plan['plan_id']}/interval",
            headers=headers,
            json={"interval_days": 1, "version": plan["version"]},
        )
        assert updated.status_code == 200, updated.text
        result = updated.json()
        assert result["interval_days"] == 1
        assert [item["due_date"] for item in result["installments"]] == [
            due_dates[0].isoformat(),
            due_dates[1].isoformat(),
            (due_dates[0] + timedelta(days=1)).isoformat(),
            (due_dates[0] + timedelta(days=2)).isoformat(),
        ]
        assert [item["status"] for item in result["installments"]] == [
            "paid",
            "paid_late",
            "pending",
            "pending",
        ]


def test_timeline_reactivates_cancelled_upcoming_reminder_after_legacy_reschedule(
    tmp_path,
) -> None:
    db = tmp_path / "reminder-reactivation.sqlite3"
    with TestClient(create_app(db, auth_secret_key=AUTH_SECRET)) as client:
        headers = _register_and_login(client, "reminder_reactivation_owner")
        clock = client.get("/api/v1/clock/me", headers=headers).json()
        created = client.post(
            "/api/v1/underwriting/applications",
            headers=headers,
            json={
                "product_id": "headphones",
                "profile": PROFILE,
                "first_due_date": clock["today"],
            },
        )
        assert created.status_code == 201, created.text
        plan = created.json()["order"]["payment_plan"]
        second_id = plan["installments"][1]["installment_id"]
        for days, version in ((7, clock["version"]), (1, clock["version"] + 1)):
            advanced = client.post(
                "/api/v1/clock/me/advance",
                headers=headers,
                json={"days": days, "version": version},
            )
            assert advanced.status_code == 200, advanced.text
        today = date.fromisoformat(advanced.json()["today"])
        with closing(sqlite3.connect(db)) as connection:
            assert connection.execute(
                "SELECT kind, status FROM reminders WHERE installment_id=? ORDER BY kind",
                (second_id,),
            ).fetchall() == [("overdue", "pending"), ("upcoming", "cancelled")]
            # Simulate a legacy reschedule that returned an overdue installment
            # to pending inside the upcoming window and removed only pending alerts.
            connection.execute(
                "UPDATE installments SET status='pending', due_date=?, version=version+1 "
                "WHERE installment_id=?",
                ((today + timedelta(days=1)).isoformat(), second_id),
            )
            connection.execute(
                "DELETE FROM reminders WHERE installment_id=? AND status='pending'",
                (second_id,),
            )
            connection.commit()
        assert client.get("/api/v1/installments", headers=headers).status_code == 200
        pending = client.get(
            "/api/v1/reminders", params={"status": "pending"}, headers=headers
        )
        assert pending.status_code == 200, pending.text
        assert (second_id, "upcoming") in [
            (row["installment_id"], row["kind"]) for row in pending.json()["items"]
        ]
        with closing(sqlite3.connect(db)) as connection:
            status, version = connection.execute(
                "SELECT status, version FROM reminders "
                "WHERE installment_id=? AND kind='upcoming' AND channel='inapp'",
                (second_id,),
            ).fetchone()
        assert status == "pending" and version >= 2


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


def test_custom_product_limit_is_localized(tmp_path) -> None:
    with TestClient(create_app(tmp_path / "custom-limit.sqlite3", auth_secret_key=AUTH_SECRET)) as client:
        owner = _register_and_login(client, "custom_limit_owner")
        for index in range(20):
            created = client.post(
                "/api/v1/products/custom",
                headers=owner,
                json={"name": f"Учебный товар {index}", "price": "100.00"},
            )
            assert created.status_code == 201, created.text
        limited = client.post(
            "/api/v1/products/custom",
            headers=owner,
            json={"name": "Сверх лимита", "price": "100.00"},
        )
        assert limited.status_code == 409
        assert limited.json()["error"]["code"] == "CUSTOM_PRODUCT_LIMIT"
        assert limited.json()["error"]["message"] == "Достигнут лимит собственных товаров."


def test_out_of_order_payment_blocks_interval_edit_with_localized_message(tmp_path) -> None:
    with TestClient(create_app(tmp_path / "payment-order.sqlite3", auth_secret_key=AUTH_SECRET)) as client:
        headers = _register_and_login(client, "payment_order_owner")
        clock = client.get("/api/v1/clock/me", headers=headers).json()
        created = client.post(
            "/api/v1/underwriting/applications",
            headers=headers,
            json={
                "product_id": "headphones",
                "profile": PROFILE,
                "first_due_date": clock["today"],
            },
        )
        assert created.status_code == 201, created.text
        plan = created.json()["order"]["payment_plan"]
        topup = client.post(
            "/api/v1/wallets/me/topup",
            headers=headers,
            json={"amount": "8000.00", "idempotency_key": "payment-order-topup"},
        )
        assert topup.status_code == 201, topup.text
        second_id = plan["installments"][1]["installment_id"]
        paid = client.post(
            f"/api/v1/installments/{second_id}/pay",
            headers=headers | {"Idempotency-Key": "payment-order-second"},
        )
        assert paid.status_code == 200, paid.text
        blocked = client.patch(
            f"/api/v1/payment-plans/{plan['plan_id']}/interval",
            headers=headers,
            json={"interval_days": 10, "version": plan["version"]},
        )
        assert blocked.status_code == 409
        assert blocked.json()["error"]["code"] == "PAYMENT_ORDER"
        assert blocked.json()["error"]["message"] == (
            "Нельзя переносить взносы перед оплаченным."
        )
