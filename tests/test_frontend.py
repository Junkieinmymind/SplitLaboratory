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
    assert 'const TOKEN_KEY = "splitlab.accessToken"' in script.text
    assert script.text.count("sessionStorage.setItem") == 1
    assert "sessionStorage.setItem(TOKEN_KEY, accessToken)" in script.text
    assert 'class="skip-link" href="#main-content"' in page.text
    assert 'id="main-content"' in page.text
    assert 'id="profile-income"' in page.text
    assert page.text.count('name="income"') == 1
    assert 'data-profile-field="income"' in page.text
    assert 'role="tablist"' in page.text
    assert 'role="tabpanel"' in page.text
    assert styles.status_code == 200
    assert '@media(max-width:560px)' in styles.text
    assert "Inter" not in styles.text
    assert "formatDateRu(item.due_date)" in script.text
    assert "channelLabel(item.channel)" in script.text
    assert "formatMultiplier(result.history_multiplier)" in script.text
    assert "formatDateRu(clockState.today)" in script.text
    assert "markTelegramUnavailable" in script.text
    assert 'await telegramAction("login", true)' in script.text
    assert "enterWorkspace(result.access_token, false, true)" in script.text
    assert "async function resetClock()" in script.text
    assert 'byId("clock-reset").addEventListener("click", resetClock)' in script.text
    assert "body.signed-in" in styles.text
    assert "#mini-nav" in styles.text


def test_personal_clock_frontend_contract_is_exposed(tmp_path) -> None:
    with TestClient(create_app(tmp_path / "clock-frontend.sqlite3")) as client:
        page = client.get("/")
        script = client.get("/static/app.js")

    assert page.status_code == 200
    assert 'id="clock-panel"' in page.text
    assert 'id="clock-date"' in page.text
    assert 'id="clock-advance-day"' in page.text
    assert 'id="clock-advance-week"' in page.text
    assert 'id="clock-reset"' in page.text
    assert 'id="clock-message"' in page.text
    assert 'id="application-date-hint"' in page.text
    assert 'name="first_due_date"' in page.text
    assert 'type="date" required' in page.text
    assert script.status_code == 200
    assert 'request("/clock/me")' in script.text
    assert 'request("/clock/me/advance"' in script.text
    assert 'request("/clock/me/reset"' in script.text
    assert "JSON.stringify({ days, version })" in script.text
    assert "JSON.stringify({ version })" in script.text
    assert "error.status === 409" in script.text
    assert "loadInstallments(1), loadReminders(1)" in script.text
    assert "clockBusy || !clockState" in script.text
    assert 'return clockState ? addCalendarDays(clockState.today, 7) : "";' in script.text
