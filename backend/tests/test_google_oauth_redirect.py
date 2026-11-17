from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import MagicMock
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session

from app.api.google_auth import GOOGLE_OAUTH_BROWSER_COOKIE
from app.auth.authorization_contract import Principal
from app.auth.security import get_current_principal
from app.database.connection import get_db
from app.main import app
from app.models.database_models import (
    GoogleOAuthConnection,
    GoogleOAuthState,
    UserAccount,
)
from app.services.google_oauth_service import (
    GoogleReconnectRequired,
    consume_google_oauth_state,
    create_google_oauth_state,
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
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/oauth/google/callback" in cookie
    assert "Max-Age=600" in cookie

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


@pytest.fixture
def oauth_engine(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'oauth.db'}")
    for model in (UserAccount, GoogleOAuthState, GoogleOAuthConnection):
        model.__table__.create(engine)
    with Session(engine) as db:
        db.add(UserAccount(
            id=7, username="ankush", password_hash="unused", role="ADMIN", is_active=True
        ))
        db.commit()
    try:
        yield engine
    finally:
        engine.dispose()


def test_state_validation_and_replay(oauth_engine):
    with Session(oauth_engine) as db:
        state = create_google_oauth_state(
            database_session=db, user_account_id=7, browser_nonce="browser-a"
        )
        for invalid_state, nonce in ((state, "browser-b"), ("unknown", "browser-a")):
            with pytest.raises(GoogleReconnectRequired, match="invalid"):
                consume_google_oauth_state(
                    database_session=db, raw_state=invalid_state, browser_nonce=nonce
                )
        assert consume_google_oauth_state(
            database_session=db, raw_state=state, browser_nonce="browser-a"
        ) == 7
        with pytest.raises(GoogleReconnectRequired, match="used"):
            consume_google_oauth_state(
                database_session=db, raw_state=state, browser_nonce="browser-a"
            )


def test_expired_state_is_rejected(oauth_engine):
    with Session(oauth_engine) as db:
        state = create_google_oauth_state(
            database_session=db, user_account_id=7, browser_nonce="browser-a"
        )
        db.execute(update(GoogleOAuthState).values(
            expires_at=datetime.now(UTC) - timedelta(seconds=1)
        ))
        db.commit()
        with pytest.raises(GoogleReconnectRequired, match="expired"):
            consume_google_oauth_state(
                database_session=db, raw_state=state, browser_nonce="browser-a"
            )


def test_callback_browser_binding_and_concurrent_replay(oauth_engine, monkeypatch):
    def get_test_db():
        with Session(oauth_engine) as db:
            yield db

    app.dependency_overrides[get_db] = get_test_db
    app.dependency_overrides[get_current_principal] = _admin
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "test-client.apps.googleusercontent.com")
    exchanged_codes = []

    async def fake_exchange(**kwargs):
        exchanged_codes.append(kwargs["authorization_code"])
        return {"refresh_token": "test-token", "scopes": []}

    monkeypatch.setattr(
        "app.api.google_auth.exchange_google_authorization_code", fake_exchange
    )
    monkeypatch.setattr(
        "app.api.google_auth.encrypt_refresh_token", lambda value: "encrypted-test-token"
    )

    with TestClient(app, follow_redirects=False) as initiating_browser:
        started = initiating_browser.post("/api/auth/google/authorize")
        assert started.status_code == 200
        nonce = initiating_browser.cookies[GOOGLE_OAUTH_BROWSER_COOKIE]
        state = parse_qs(urlparse(started.json()["authorization_url"]).query)["state"][0]
    params = {"state": state, "code": "test-code"}
    callback = "/oauth/google/callback"
    with TestClient(app, follow_redirects=False) as other_browser:
        denied = other_browser.get(callback, params=params)
    assert denied.headers["location"] == "/?google_oauth=error"
    assert exchanged_codes == []

    simultaneous = Barrier(2)

    def concurrent_consume(**kwargs):
        simultaneous.wait(timeout=5)
        return consume_google_oauth_state(**kwargs)

    monkeypatch.setattr("app.api.google_auth.consume_google_oauth_state", concurrent_consume)

    def send_callback():
        with TestClient(app, follow_redirects=False) as browser:
            browser.cookies.set(GOOGLE_OAUTH_BROWSER_COOKIE, nonce, path=callback)
            return browser.get(callback, params=params).headers["location"]

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(send_callback)
        second = executor.submit(send_callback)
        assert sorted((first.result(), second.result())) == [
            "/?google_oauth=connected", "/?google_oauth=error"
        ]
    assert exchanged_codes == ["test-code"]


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
