"""Integration tests for the C1 authentication and account administration API."""

from __future__ import annotations

import asyncio
import sqlite3
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pwdlib import PasswordHash
from tortoise import Tortoise

from splitlab.api import create_app
from splitlab.db import build_tortoise_config
from splitlab.models import User

AUTH_SECRET = "test-only-auth-secret-that-is-long-enough-1234567890"


def test_register_login_me_and_versioned_profile_update(tmp_path) -> None:
    database_path = tmp_path / "auth-register.sqlite3"
    with TestClient(create_app(database_path, auth_secret_key=AUTH_SECRET)) as client:
        registered = client.post(
            "/api/v1/auth/register",
            json={
                "username": "Demo_User",
                "password": "correct horse battery staple",
                "display_name": "Demo User",
            },
        )
        assert registered.status_code == 201
        assert registered.headers.get("X-Request-ID")
        created = registered.json()
        assert created["username"] == "demo_user"
        assert created["role"] == "user"
        assert created["is_active"] is True
        assert created["version"] == 1
        assert "password_hash" not in created

        role_override = client.post(
            "/api/v1/auth/register",
            json={
                "username": "role_override",
                "password": "correct horse battery staple",
                "role": "admin",
            },
        )
        assert role_override.status_code == 422

        duplicate = client.post(
            "/api/v1/auth/register",
            json={
                "username": "DEMO_USER",
                "password": "another secure password",
            },
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["error"]["code"] == "USERNAME_EXISTS"

        too_short = client.post(
            "/api/v1/auth/register",
            json={"username": "shortpass", "password": "too-short"},
        )
        assert too_short.status_code == 422

        login = client.post(
            "/api/v1/auth/login",
            json={
                "username": "DEMO_USER",
                "password": "correct horse battery staple",
            },
        )
        assert login.status_code == 200
        token = login.json()["access_token"]
        assert login.json()["token_type"] == "bearer"
        assert login.json()["expires_in"] == 3600

        headers = {"Authorization": f"Bearer {token}"}
        me = client.get("/api/v1/auth/me", headers=headers)
        assert me.status_code == 200
        assert me.json()["user_id"] == created["user_id"]
        assert me.json()["role"] == "user"

        update = client.patch(
            "/api/v1/users/me",
            headers=headers,
            json={"version": 1, "display_name": "Updated Demo"},
        )
        assert update.status_code == 200
        assert update.json()["display_name"] == "Updated Demo"
        assert update.json()["version"] == 2

        stale_update = client.patch(
            "/api/v1/users/me",
            headers=headers,
            json={"version": 1, "display_name": "Stale Write"},
        )
        assert stale_update.status_code == 409
        assert stale_update.json()["error"]["code"] == "VERSION_CONFLICT"

        wrong_password = client.post(
            "/api/v1/auth/login",
            json={"username": "demo_user", "password": "wrong password"},
        )
        assert wrong_password.status_code == 401
        unknown_username = client.post(
            "/api/v1/auth/login",
            json={"username": "not_registered", "password": "wrong password"},
        )
        assert unknown_username.status_code == 401

        missing_bearer = client.get("/api/v1/auth/me")
        assert missing_bearer.status_code == 401

    with sqlite3.connect(database_path) as connection:
        user_row = connection.execute(
            "SELECT password_hash, role FROM users WHERE username = ?",
            ("demo_user",),
        ).fetchone()
        wallet_count = connection.execute(
            "SELECT COUNT(*) FROM wallets WHERE user_id = ?",
            (created["user_id"],),
        ).fetchone()[0]
    assert user_row[0].startswith("$argon2")
    assert user_row[1] == "user"
    assert wallet_count == 1


def test_admin_can_list_and_disable_users_with_audit_and_token_revocation(
    tmp_path,
) -> None:
    database_path = tmp_path / "auth-admin.sqlite3"
    admin_id = str(uuid4())
    target_id = str(uuid4())

    async def seed_accounts() -> None:
        await Tortoise.init(config=build_tortoise_config(database_path))
        try:
            await Tortoise.generate_schemas(safe=True)
            hasher = PasswordHash.recommended()
            await User.create(
                user_id=admin_id,
                username="operator_admin",
                password_hash=hasher.hash("admin test password 123"),
                role="admin",
                is_active=True,
            )
            await User.create(
                user_id=target_id,
                username="demo_target",
                password_hash=hasher.hash("target test password 123"),
                role="user",
                is_active=True,
            )
        finally:
            await Tortoise.close_connections()

    asyncio.run(seed_accounts())

    with TestClient(create_app(database_path, auth_secret_key=AUTH_SECRET)) as client:
        admin_login = client.post(
            "/api/v1/auth/login",
            json={
                "username": "operator_admin",
                "password": "admin test password 123",
            },
        )
        target_login = client.post(
            "/api/v1/auth/login",
            json={
                "username": "demo_target",
                "password": "target test password 123",
            },
        )
        assert admin_login.status_code == 200
        assert target_login.status_code == 200
        admin_headers = {
            "Authorization": f"Bearer {admin_login.json()['access_token']}"
        }
        target_headers = {
            "Authorization": f"Bearer {target_login.json()['access_token']}"
        }

        forbidden = client.get("/api/v1/admin/users", headers=target_headers)
        assert forbidden.status_code == 403

        ordinary_risk_rules = client.get(
            "/api/v1/admin/risk-rules",
            headers=target_headers,
        )
        assert ordinary_risk_rules.status_code == 403

        risk_rules = client.get("/api/v1/admin/risk-rules", headers=admin_headers)
        assert risk_rules.status_code == 200
        assert risk_rules.json()["risk_rules"]["maximum_limit"] == "30000.00"
        assert risk_rules.json()["risk_rules"]["minimum_limit"] == "1000.00"
        assert risk_rules.json()["risk_rules"]["rounding_step"] == "100.00"

        listing = client.get(
            "/api/v1/admin/users?page=1&page_size=10",
            headers=admin_headers,
        )
        assert listing.status_code == 200
        assert listing.json()["total"] == 2
        assert {item["username"] for item in listing.json()["items"]} == {
            "operator_admin",
            "demo_target",
        }

        disabled = client.patch(
            f"/api/v1/admin/users/{target_id}",
            headers=admin_headers,
            json={"is_active": False, "version": 1},
        )
        assert disabled.status_code == 200
        assert disabled.json()["is_active"] is False
        assert disabled.json()["version"] == 2

        revoked = client.get("/api/v1/auth/me", headers=target_headers)
        assert revoked.status_code == 401

        stale_disable = client.patch(
            f"/api/v1/admin/users/{target_id}",
            headers=admin_headers,
            json={"is_active": False, "version": 1},
        )
        assert stale_disable.status_code == 409

        self_disable = client.patch(
            f"/api/v1/admin/users/{admin_id}",
            headers=admin_headers,
            json={"is_active": False, "version": 1},
        )
        assert self_disable.status_code == 409
        assert self_disable.json()["error"]["code"] == "CANNOT_DISABLE_SELF"

    with sqlite3.connect(database_path) as connection:
        audit = connection.execute(
            """
            SELECT actor_id, action, entity_type, entity_id, details
            FROM audit_log
            WHERE entity_id = ?
            """,
            (target_id,),
        ).fetchone()
    assert audit is not None
    assert audit[0] == admin_id
    assert audit[1:4] == ("user.disable", "user", target_id)
    assert '"new_is_active":false' in audit[4]


def test_auth_endpoints_are_disabled_without_a_configured_secret(tmp_path) -> None:
    with TestClient(create_app(tmp_path / "no-auth-secret.sqlite3")) as client:
        response = client.post(
            "/api/v1/auth/register",
            json={
                "username": "demo_user",
                "password": "correct horse battery staple",
            },
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "AUTH_NOT_CONFIGURED"


def test_public_environment_refuses_to_start_without_a_strong_secret(
    tmp_path,
    monkeypatch,
) -> None:
    from dataclasses import replace

    import splitlab.api as api_module

    monkeypatch.setattr(
        api_module,
        "settings",
        replace(api_module.settings, app_env="production", auth_jwt_secret=None),
    )
    with pytest.raises(RuntimeError, match="AUTH_JWT_SECRET"):
        create_app(tmp_path / "production-no-secret.sqlite3")



def test_synthetic_profile_requires_opt_in_and_can_be_revoked(tmp_path) -> None:
    database_path = tmp_path / "auth-profile-consent.sqlite3"
    with TestClient(create_app(database_path, auth_secret_key=AUTH_SECRET)) as client:
        registered = client.post(
            "/api/v1/auth/register",
            json={
                "username": "profile_owner",
                "password": "correct horse battery staple",
            },
        )
        assert registered.status_code == 201
        login = client.post(
            "/api/v1/auth/login",
            json={
                "username": "profile_owner",
                "password": "correct horse battery staple",
            },
        )
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        without_consent = client.patch(
            "/api/v1/users/me",
            headers=headers,
            json={
                "version": 1,
                "profile": {
                    "income": "90000.00",
                    "monthly_expenses": "35000.00",
                    "existing_obligations": "10000.00",
                },
            },
        )
        assert without_consent.status_code == 422
        assert without_consent.json()["error"]["code"] == "VALIDATION_ERROR"
        assert without_consent.json()["error"]["message"] == (
            "Запрос не прошёл проверку формата и ограничений."
        )

        granted = client.patch(
            "/api/v1/users/me",
            headers=headers,
            json={
                "version": 1,
                "profile_storage_consent": True,
                "profile": {
                    "income": "90000.50",
                    "monthly_expenses": "35000.00",
                    "existing_obligations": "10000.00",
                },
            },
        )
        assert granted.status_code == 200
        assert granted.json()["version"] == 2

        with sqlite3.connect(database_path) as connection:
            saved = connection.execute(
                """
                SELECT monthly_income_minor, monthly_expenses_minor,
                       monthly_obligations_minor
                FROM demo_profiles
                WHERE user_id = ?
                """,
                (registered.json()["user_id"],),
            ).fetchone()
        assert saved == (9_000_050, 3_500_000, 1_000_000)

        revoked = client.patch(
            "/api/v1/users/me",
            headers=headers,
            json={"version": 2, "profile_storage_consent": False},
        )
        assert revoked.status_code == 200
        assert revoked.json()["version"] == 3

        with sqlite3.connect(database_path) as connection:
            profile_count = connection.execute(
                "SELECT COUNT(*) FROM demo_profiles WHERE user_id = ?",
                (registered.json()["user_id"],),
            ).fetchone()[0]
            actions = connection.execute(
                """
                SELECT action, details
                FROM audit_log
                WHERE entity_id = ?
                ORDER BY created_at
                """,
                (registered.json()["user_id"],),
            ).fetchall()
        assert profile_count == 0
        assert [row[0] for row in actions] == [
            "profile.consent.granted",
            "profile.consent.revoked",
        ]
        # Audit metadata records consent changes, never the profile values.
        assert all("9000000" not in row[1] for row in actions)
