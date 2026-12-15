from fastapi.testclient import TestClient

from splitlab.api import create_app

PROFILE = {
    "income": "90000.50",
    "monthly_expenses": "35000.00",
    "existing_obligations": "10000.25",
}


def account(client, name):
    payload = {"username": name, "password": "a synthetic password"}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    token = client.post("/api/v1/auth/login", json=payload).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_profile_lifecycle(tmp_path):
    me = "/api/v1/users/me"
    read = me + "/profile"
    preview = "/api/v1/underwriting/me/limit"
    apply = "/api/v1/underwriting/applications"
    with TestClient(create_app(tmp_path / "demo.sqlite3", auth_secret_key="x" * 48)) as client:
        assert client.get(read).status_code == 401
        owner = account(client, "profile_owner")
        other = account(client, "profile_other")
        assert client.post(preview, json=PROFILE, headers=owner).json()["available_limit"] == "10100.00"
        initial = client.get(read, headers=owner).json()
        assert initial["profile"] is None
        version = initial["version"]
        for invalid in [{"profile_storage_consent": True}, {"profile": PROFILE},
                        {"profile_storage_consent": False, "profile": PROFILE}]:
            assert client.patch(me, json={"version": version, **invalid}, headers=owner).status_code == 422
        invalid = {"product_id": "headphones", "profile_storage_consent": True}
        assert client.post(apply, json=invalid, headers=owner).status_code == 422
        payload = {"version": version, "display_name": "  Демо  ",
                   "profile_storage_consent": True, "profile": PROFILE}
        assert client.patch(me, json=payload, headers=owner).status_code == 200
        response = client.get(read, headers=owner)
        assert response.headers["cache-control"] == "no-store"
        saved = response.json()
        assert saved["display_name"] == "Демо"
        assert saved["profile"] == PROFILE
        assert client.get(read, headers=other).json()["profile"] is None
        assert client.get(preview, headers=owner).json()["available_limit"] == "10100.00"
        change = {"product_id": "headphones", "profile_storage_consent": True,
                  "profile": PROFILE | {"income": "98000.00"}}
        result = client.post(apply, json=change, headers=owner)
        assert result.status_code == 201, result.text
        assert result.json()["explanation"]
        revoke = {"version": saved["version"], "profile_storage_consent": False}
        assert client.patch(me, json=revoke, headers=owner).status_code == 409
        latest = client.get(read, headers=owner).json()
        assert latest["profile"] == change["profile"]
        revoke["version"] = latest["version"]
        assert client.patch(me, json=revoke, headers=owner).status_code == 200
        assert client.get(read, headers=owner).json()["profile"] is None
        assert client.get(preview, headers=owner).status_code == 422
        assert client.get("/api/v1/orders", headers=owner).json()["total"] == 1
