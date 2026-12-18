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
    assert "Требует внимания" in script.text
    assert "reminderStatusLabel(item.status)" in script.text
    assert "localStorage" not in script.text
    assert "sessionStorage" not in script.text
    assert styles.status_code == 200
    assert "@media(max-width:560px)" in styles.text


def test_personal_clock_frontend_contract_is_exposed(tmp_path) -> None:
    with TestClient(create_app(tmp_path / "clock-frontend.sqlite3")) as client:
        page = client.get("/")
        script = client.get("/static/app.js")

    assert page.status_code == 200
    assert 'id="clock-panel"' in page.text
    assert 'id="clock-date"' in page.text
    assert 'id="clock-advance-day"' in page.text
    assert 'id="clock-advance-week"' in page.text
    assert 'id="clock-message"' in page.text
    assert 'id="application-date-hint"' in page.text
    assert 'name="first_due_date"' in page.text
    assert 'type="date" required' in page.text
    assert script.status_code == 200
    assert 'request("/clock/me")' in script.text
    assert 'request("/clock/me/advance"' in script.text
    assert "JSON.stringify({ days, version })" in script.text
    assert "error.status === 409" in script.text
    assert "loadInstallments(1), loadReminders(1)" in script.text
    assert "clockBusy || !clockState" in script.text
    assert 'return clockState ? addCalendarDays(clockState.today, 7) : "";' in script.text
