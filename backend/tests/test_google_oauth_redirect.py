from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app.auth.authorization_contract import Principal
from app.auth.security import get_current_principal
from app.database.connection import get_db
from app.main import app
from app.services.google_oauth_service import (
    GoogleReconnectRequired,
    consume_google_oauth_state,
)


@pytest.fixture(autouse=True)
def preserve_dependency_overrides():
    original = app.dependency_overrides.copy()
    try:
        yield
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(original)


def _admin():
    return Principal(
        sub="ankush",
        role="ADMIN",
    )


def _viewer():
    return Principal(
        sub="viewer",
        role="VIEWER",
    )


def test_admin_can_start_google_oauth(monkeypatch):
    db = MagicMock()

    account = SimpleNamespace(
        id=7,
        username="ankush",
        is_active=True,
    )

    db.query.return_value.filter.return_value.first.return_value = (
        account
    )

    monkeypatch.setenv(
        "GOOGLE_OAUTH_CLIENT_ID",
        "test-client.apps.googleusercontent.com",
    )

    monkeypatch.setattr(
        "app.api.google_auth.create_google_oauth_state",
        lambda **kwargs: "opaque-test-state",
    )

    app.dependency_overrides[get_current_principal] = _admin
    app.dependency_overrides[get_db] = lambda: db

    client = TestClient(app)

    response = client.post(
        "/api/auth/google/authorize"
    )

    assert response.status_code == 200

    authorization_url = response.json()[
        "authorization_url"
    ]

    parsed = urlparse(authorization_url)
    query = parse_qs(parsed.query)

    assert parsed.scheme == "https"
    assert parsed.netloc == "accounts.google.com"
    assert parsed.path == "/o/oauth2/v2/auth"

    assert query["client_id"] == [
        "test-client.apps.googleusercontent.com"
    ]
    assert query["response_type"] == ["code"]
    assert query["state"] == ["opaque-test-state"]
    assert query["access_type"] == ["offline"]
    assert query["prompt"] == ["consent"]

    assert query["redirect_uri"][0].endswith(
        "/oauth/google/callback"
    )


def test_viewer_cannot_start_google_oauth():
    app.dependency_overrides[get_current_principal] = (
        _viewer
    )
    app.dependency_overrides[get_db] = lambda: MagicMock()

    client = TestClient(app)

    response = client.post(
        "/api/auth/google/authorize"
    )

    assert response.status_code == 403


def test_missing_oauth_client_id_returns_503(monkeypatch):
    monkeypatch.delenv(
        "GOOGLE_OAUTH_CLIENT_ID",
        raising=False,
    )

    db = MagicMock()
    account = SimpleNamespace(
        id=7,
        username="ankush",
        is_active=True,
    )
    db.query.return_value.filter.return_value.first.return_value = (
        account
    )

    app.dependency_overrides[get_current_principal] = _admin
    app.dependency_overrides[get_db] = lambda: db

    client = TestClient(app)

    response = client.post(
        "/api/auth/google/authorize"
    )

    assert response.status_code == 503
    assert (
        response.json()["detail"]["code"]
        == "GOOGLE_AUTH_UNAVAILABLE"
    )


def test_valid_state_is_consumed_once():
    db = MagicMock()

    state_row = SimpleNamespace(
        user_account_id=7,
        used_at=None,
        expires_at=(
            datetime.now(timezone.utc)
            + timedelta(minutes=5)
        ),
    )

    db.query.return_value.filter.return_value.first.return_value = (
        state_row
    )

    user_id = consume_google_oauth_state(
        database_session=db,
        raw_state="valid-state",
    )

    assert user_id == 7
    assert state_row.used_at is not None
    db.commit.assert_called_once()


def test_replayed_state_is_rejected():
    db = MagicMock()

    state_row = SimpleNamespace(
        user_account_id=7,
        used_at=datetime.now(timezone.utc),
        expires_at=(
            datetime.now(timezone.utc)
            + timedelta(minutes=5)
        ),
    )

    db.query.return_value.filter.return_value.first.return_value = (
        state_row
    )

    with pytest.raises(
        GoogleReconnectRequired,
        match="already been used",
    ):
        consume_google_oauth_state(
            database_session=db,
            raw_state="replayed-state",
        )


def test_expired_state_is_rejected():
    db = MagicMock()

    state_row = SimpleNamespace(
        user_account_id=7,
        used_at=None,
        expires_at=(
            datetime.now(timezone.utc)
            - timedelta(seconds=1)
        ),
    )

    db.query.return_value.filter.return_value.first.return_value = (
        state_row
    )

    with pytest.raises(
        GoogleReconnectRequired,
        match="expired",
    ):
        consume_google_oauth_state(
            database_session=db,
            raw_state="expired-state",
        )


def test_invalid_state_is_rejected():
    db = MagicMock()

    db.query.return_value.filter.return_value.first.return_value = (
        None
    )

    with pytest.raises(
        GoogleReconnectRequired,
        match="invalid",
    ):
        consume_google_oauth_state(
            database_session=db,
            raw_state="unknown-state",
        )


def test_callback_saves_connection_and_returns_safe_url(
    monkeypatch,
):
    db = MagicMock()

    account = SimpleNamespace(
        id=7,
        username="ankush",
        is_active=True,
    )

    db.query.return_value.filter.return_value.first.side_effect = [
        account,
        None,
    ]

    monkeypatch.setattr(
        "app.api.google_auth.consume_google_oauth_state",
        lambda **kwargs: 7,
    )

    async def fake_exchange(**kwargs):
        assert kwargs["authorization_code"] == (
            "secret-google-code"
        )
        assert kwargs["redirect_uri"].endswith(
            "/oauth/google/callback"
        )
        return {
            "refresh_token": "secret-refresh-token",
            "scopes": [
                "https://www.googleapis.com/auth/drive.readonly"
            ],
        }

    monkeypatch.setattr(
        "app.api.google_auth."
        "exchange_google_authorization_code",
        fake_exchange,
    )

    monkeypatch.setattr(
        "app.api.google_auth.encrypt_refresh_token",
        lambda value: "encrypted-refresh-token",
    )

    app.dependency_overrides[get_db] = lambda: db

    client = TestClient(
        app,
        follow_redirects=False,
    )

    response = client.get(
        "/oauth/google/callback",
        params={
            "code": "secret-google-code",
            "state": "opaque-state",
        },
    )

    assert response.status_code == 303
    assert response.headers["location"] == (
        "/?google_oauth=connected"
    )

    location = response.headers["location"]

    assert "secret-google-code" not in location
    assert "opaque-state" not in location
    assert "secret-refresh-token" not in location

    db.add.assert_called_once()
    db.commit.assert_called_once()


def test_callback_invalid_state_returns_safe_error(
    monkeypatch,
):
    db = MagicMock()

    def reject_state(**kwargs):
        raise GoogleReconnectRequired(
            "Google OAuth state is invalid"
        )

    monkeypatch.setattr(
        "app.api.google_auth.consume_google_oauth_state",
        reject_state,
    )

    app.dependency_overrides[get_db] = lambda: db

    client = TestClient(
        app,
        follow_redirects=False,
    )

    response = client.get(
        "/oauth/google/callback",
        params={
            "code": "secret-code",
            "state": "bad-state",
        },
    )

    assert response.status_code == 303
    assert response.headers["location"] == (
        "/?google_oauth=error"
    )

    location = response.headers["location"]

    assert "secret-code" not in location
    assert "bad-state" not in location

    db.rollback.assert_called_once()
