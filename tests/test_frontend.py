from __future__ import annotations

from fastapi.testclient import TestClient

from splitlab.api import create_app


def test_authenticated_workspace_assets_are_served(tmp_path) -> None:
    with TestClient(create_app(tmp_path / "frontend.sqlite3")) as client:
        page = client.get("/")
        script = client.get("/static/app.js")
        styles = client.get("/static/styles.css")

    assert page.status_code == 200
    assert 'id="login-form"' in page.text
    assert 'id="register-form"' in page.text
    assert 'id="workspace"' in page.text
    assert '<a href="#catalog" class="auth-only" hidden>Каталог</a>' in page.text
    assert 'id="catalog"' in page.text
    assert 'id="payments"' in page.text
    assert script.status_code == 200
    for endpoint in (
        "/auth/register",
        "/auth/login",
        "/auth/me",
        "/wallets/me",
        "/wallets/me/topup",
        "/wallets/me/transactions",
        "/products",
        "/underwriting/me/limit",
        "/underwriting/applications",
        "/orders",
        "/installments",
        "/reminders",
    ):
        assert endpoint in script.text
    assert '"/installments/"' in script.text
    assert "Idempotency-Key" in script.text
    assert "profile_storage_consent: false" in script.text
    assert "Черновик, ожидает отправки" in script.text
    assert "reminderStatusLabel(item.status)" in script.text
    assert "localStorage" not in script.text
    assert "sessionStorage" not in script.text
    assert styles.status_code == 200
    assert "@media(max-width:560px)" in styles.text
