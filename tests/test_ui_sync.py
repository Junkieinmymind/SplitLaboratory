"""One release must serve a consistent, revalidated Mini App shell."""

from fastapi.testclient import TestClient

from splitlab.api import create_app


def test_ui_revision_and_cache_policy(tmp_path):
    with TestClient(create_app(tmp_path / "assets.sqlite3", auth_secret_key="a"*48)) as client:
        responses = [client.get(path) for path in
                     ("/", "/?source=telegram", "/static/app.js", "/static/styles.css", "/api/health")]
        assert all(response.status_code == 200 for response in responses)
        assert len({response.headers["X-SplitLab-UI"] for response in responses}) == 1
        assert all(response.headers["Cache-Control"] == "no-store" for response in responses)
        assert responses[0].content == responses[1].content
        denied = client.get("/api/v1/wallets/me")
        assert denied.status_code == 401 and denied.headers["Cache-Control"] == "no-store"
