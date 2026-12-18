"""A failure after the debit must roll back all four payment writes."""

import sqlite3
from contextlib import closing
from dataclasses import replace

from fastapi.testclient import TestClient

from splitlab import bnpl, explanations
from splitlab.api import create_app


def test_payment_failure_after_debit_rolls_back(tmp_path, monkeypatch):
    monkeypatch.setattr(explanations, "settings", replace(explanations.settings, gigachat_credentials=None))
    path = tmp_path / "atomic.sqlite3"
    app = create_app(path, auth_secret_key="a" * 48)
    with TestClient(app, raise_server_exceptions=False) as client:
        body = {"username": "rollback_user", "password": "synthetic password"}
        assert client.post("/api/v1/auth/register", json=body).status_code == 201
        token = client.post("/api/v1/auth/login", json=body).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        seed = {"amount": "8000.00", "idempotency_key": "atomic-topup"}
        assert client.post("/api/v1/wallets/me/topup", headers=headers, json=seed).status_code == 201
        result = client.post("/api/v1/underwriting/applications", headers=headers, json={
            "product_id": "headphones",
            "profile": {"income": "90000.00", "monthly_expenses": "35000.00",
                        "existing_obligations": "10000.00"},
        })
        assert result.status_code == 201
        part = result.json()["order"]["payment_plan"]["installments"][0]
        pay = f"/api/v1/installments/{part['installment_id']}/pay"
        headers["Idempotency-Key"] = "atomic-payment"

        def snapshot():
            with closing(sqlite3.connect(path)) as db:
                return [db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
                        for table in ("payments", "wallet_transactions", "wallets",
                                      "installments", "reminders")]

        reached = []

        async def fail_after_debit(installment_id, connection):
            reached.append(installment_id)
            raise RuntimeError("synthetic failure after installment update")

        before = snapshot()
        with monkeypatch.context() as patch:
            patch.setattr(bnpl, "close_alerts", fail_after_debit)
            assert client.post(pay, headers=headers).status_code == 500
        assert reached == [part["installment_id"]]
        assert snapshot() == before
        assert client.post(pay, headers=headers).json()["already_processed"] is False
        assert client.post(pay, headers=headers).json()["already_processed"] is True
