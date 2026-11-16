from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.services.google_oauth_service import (
    GoogleOAuthConfigurationError,
    GoogleReconnectRequired,
    refresh_google_access_token,
)


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class FakeClient:
    def __init__(self, response):
        self.response = response
        self.requests = []

    async def post(self, url, data):
        self.requests.append(
            {
                "url": url,
                "data": data,
            }
        )
        return self.response


@pytest.mark.anyio
async def test_connected_user_refreshes_access_token(
    monkeypatch,
):
    db = MagicMock()

    connection = SimpleNamespace(
        encrypted_refresh_token="encrypted",
        is_active=True,
    )

    monkeypatch.setenv(
        "GOOGLE_OAUTH_CLIENT_ID",
        "client-id",
    )
    monkeypatch.setenv(
        "GOOGLE_OAUTH_CLIENT_SECRET",
        "client-secret",
    )

    client = FakeClient(
        FakeResponse(
            200,
            {
                "access_token": "google-access-token",
                "expires_in": 3600,
                "token_type": "Bearer",
            },
        )
    )

    monkeypatch.setattr(
        "app.services.google_oauth_service."
        "get_user_google_connection",
        lambda **kwargs: connection,
    )

    monkeypatch.setattr(
        "app.services.google_oauth_service."
        "decrypt_refresh_token",
        lambda value: "google-refresh-token",
    )

    token = await refresh_google_access_token(
        database_session=db,
        subject="alice",
        client=client,
    )

    assert token == "google-access-token"
    assert len(client.requests) == 1

    request = client.requests[0]

    assert (
        request["data"]["refresh_token"]
        == "google-refresh-token"
    )

    assert (
        request["data"]["grant_type"]
        == "refresh_token"
    )

    db.commit.assert_not_called()


@pytest.mark.anyio
async def test_revoked_refresh_token_requires_reconnect(
    monkeypatch,
):
    db = MagicMock()

    connection = SimpleNamespace(
        encrypted_refresh_token="encrypted",
        is_active=True,
    )

    monkeypatch.setenv(
        "GOOGLE_OAUTH_CLIENT_ID",
        "client-id",
    )
    monkeypatch.setenv(
        "GOOGLE_OAUTH_CLIENT_SECRET",
        "client-secret",
    )

    client = FakeClient(
        FakeResponse(
            400,
            {
                "error": "invalid_grant",
            },
        )
    )

    monkeypatch.setattr(
        "app.services.google_oauth_service."
        "get_user_google_connection",
        lambda **kwargs: connection,
    )

    monkeypatch.setattr(
        "app.services.google_oauth_service."
        "decrypt_refresh_token",
        lambda value: "revoked-refresh-token",
    )

    with pytest.raises(GoogleReconnectRequired):
        await refresh_google_access_token(
            database_session=db,
            subject="alice",
            client=client,
        )

    assert connection.is_active is False
    db.commit.assert_called_once()


@pytest.mark.anyio
@pytest.mark.parametrize("error_code", ["invalid_client", "unauthorized_client"])
async def test_oauth_client_error_preserves_connection(monkeypatch, error_code):
    db = MagicMock()
    connection = SimpleNamespace(
        encrypted_refresh_token="encrypted",
        is_active=True,
    )
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "client-id")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "client-secret")
    monkeypatch.setattr(
        "app.services.google_oauth_service.get_user_google_connection",
        lambda **kwargs: connection,
    )
    monkeypatch.setattr(
        "app.services.google_oauth_service.decrypt_refresh_token",
        lambda value: "google-refresh-token",
    )

    with pytest.raises(GoogleOAuthConfigurationError):
        await refresh_google_access_token(
            database_session=db,
            subject="alice",
            client=FakeClient(FakeResponse(401, {"error": error_code})),
        )

    assert connection.is_active is True
    db.commit.assert_not_called()
