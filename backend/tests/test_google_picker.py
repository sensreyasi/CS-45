import pytest
from fastapi.testclient import TestClient

from app.api.google_picker import get_current_principal
from app.auth.authorization_contract import Principal
from app.main import app


@pytest.fixture(autouse=True)
def preserve_dependency_overrides():
    original = app.dependency_overrides.copy()

    try:
        yield
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(original)



def test_picker_config_returns_expected_fields(monkeypatch):
    monkeypatch.setenv("GOOGLE_PICKER_API_KEY", "test-api-key")
    monkeypatch.setenv("GOOGLE_PICKER_APP_ID", "test-app-id")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "test-client-id.apps.googleusercontent.com")

    app.dependency_overrides[get_current_principal] = lambda: Principal(
        sub="ankush",
        role="ADMIN",
    )

    try:
        client = TestClient(app)
        response = client.get("/api/v1/google-picker/config")

        assert response.status_code == 200
        assert response.json() == {
            "api_key": "test-api-key",
            "app_id": "test-app-id",
            "oauth_client_id": "test-client-id.apps.googleusercontent.com",
            "token_endpoint": "/api/v1/google-picker/token",
        }
    finally:
        app.dependency_overrides.clear()


def test_picker_config_missing_settings_returns_503(monkeypatch):
    monkeypatch.delenv("GOOGLE_PICKER_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_PICKER_APP_ID", raising=False)

    app.dependency_overrides[get_current_principal] = lambda: Principal(
        sub="ankush",
        role="ADMIN",
    )

    try:
        client = TestClient(app)
        response = client.get("/api/v1/google-picker/config")

        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "GOOGLE_PICKER_UNAVAILABLE"
    finally:
        app.dependency_overrides.clear()


def test_picker_token_returns_access_token(monkeypatch):
    async def fake_refresh_google_access_token(
        database_session,
        subject,
    ):
        assert subject == "ankush"
        return "short-lived-access-token"

    monkeypatch.setattr(
        "app.api.google_picker.refresh_google_access_token",
        fake_refresh_google_access_token,
    )

    app.dependency_overrides[get_current_principal] = lambda: Principal(
        sub="ankush",
        role="ADMIN",
    )

    from app.database.connection import get_db

    app.dependency_overrides[get_db] = lambda: object()

    try:
        client = TestClient(app)
        response = client.get("/api/v1/google-picker/token")

        assert response.status_code == 200
        assert response.json() == {
            "access_token": "short-lived-access-token",
            "token_type": "Bearer",
        }
    finally:
        app.dependency_overrides.clear()


def test_picker_token_reconnect_required(monkeypatch):
    from app.services.google_oauth_service import GoogleReconnectRequired

    async def fake_refresh_google_access_token(
        database_session,
        subject,
    ):
        raise GoogleReconnectRequired("Reconnect required")

    monkeypatch.setattr(
        "app.api.google_picker.refresh_google_access_token",
        fake_refresh_google_access_token,
    )

    app.dependency_overrides[get_current_principal] = lambda: Principal(
        sub="ankush",
        role="ADMIN",
    )

    from app.database.connection import get_db

    app.dependency_overrides[get_db] = lambda: object()

    try:
        client = TestClient(app)
        response = client.get("/api/v1/google-picker/token")

        assert response.status_code == 401
        assert (
            response.json()["detail"]["code"]
            == "GOOGLE_RECONNECT_REQUIRED"
        )
    finally:
        app.dependency_overrides.clear()


def test_picker_config_does_not_expose_backend_secrets(monkeypatch):
    monkeypatch.setenv("GOOGLE_PICKER_API_KEY", "public-picker-key")
    monkeypatch.setenv("GOOGLE_PICKER_APP_ID", "picker-app-id")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "test-client-id.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "super-secret")
    monkeypatch.setenv(
        "GOOGLE_OAUTH_TOKEN_ENCRYPTION_KEY",
        "private-encryption-key",
    )

    app.dependency_overrides[get_current_principal] = lambda: Principal(
        sub="ankush",
        role="ADMIN",
    )

    try:
        client = TestClient(app)
        response = client.get("/api/v1/google-picker/config")

        assert response.status_code == 200

        payload = response.json()

        assert "client_secret" not in payload
        assert "refresh_token" not in payload
        assert "encryption_key" not in payload

        text = response.text

        assert "super-secret" not in text
        assert "private-encryption-key" not in text
    finally:
        app.dependency_overrides.clear()
