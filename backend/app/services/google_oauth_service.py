from __future__ import annotations

import hashlib
import os
import secrets
from datetime import UTC, datetime, timedelta

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models.database_models import (
    GoogleOAuthConnection,
    GoogleOAuthState,
    UserAccount,
)

GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"


class GoogleOAuthError(Exception):
    """Base error for Google OAuth connection failures."""


class GoogleReconnectRequired(GoogleOAuthError):
    """Raised when the user must reconnect their Google account."""


class GoogleOAuthConfigurationError(GoogleOAuthError):
    """Raised when backend Google OAuth configuration is unavailable."""


def _fernet() -> Fernet:
    key = (
        os.getenv("GOOGLE_OAUTH_TOKEN_ENCRYPTION_KEY")
        or ""
    ).strip()

    if not key:
        raise GoogleOAuthConfigurationError(
            "Google OAuth token encryption is not configured"
        )

    try:
        return Fernet(key.encode("utf-8"))
    except (ValueError, TypeError) as error:
        raise GoogleOAuthConfigurationError(
            "Google OAuth token encryption configuration is invalid"
        ) from error


def encrypt_refresh_token(refresh_token: str) -> str:
    if not refresh_token or not refresh_token.strip():
        raise ValueError("Refresh token must not be blank")

    return (
        _fernet()
        .encrypt(refresh_token.encode("utf-8"))
        .decode("utf-8")
    )


def decrypt_refresh_token(
    encrypted_refresh_token: str,
) -> str:
    try:
        return (
            _fernet()
            .decrypt(
                encrypted_refresh_token.encode("utf-8")
            )
            .decode("utf-8")
        )
    except (InvalidToken, ValueError, TypeError) as error:
        raise GoogleReconnectRequired(
            "Google connection cannot be used"
        ) from error


def get_user_google_connection(
    *,
    database_session: Session,
    subject: str,
) -> GoogleOAuthConnection:
    account = (
        database_session.query(UserAccount)
        .filter(UserAccount.username == subject)
        .first()
    )

    if account is None or not account.is_active:
        raise GoogleReconnectRequired(
            "Google account connection is unavailable"
        )

    connection = (
        database_session.query(GoogleOAuthConnection)
        .filter(
            GoogleOAuthConnection.user_account_id
            == account.id
        )
        .first()
    )

    if connection is None or not connection.is_active:
        raise GoogleReconnectRequired(
            "Google account connection is required"
        )

    return connection


GOOGLE_OAUTH_STATE_TTL_MINUTES = 10


def _browser_bound_state_digest(raw_state: str, browser_nonce: str) -> str:
    return hashlib.sha256(f"{raw_state}:{browser_nonce}".encode()).hexdigest()


def create_google_oauth_state(
    *,
    database_session: Session,
    user_account_id: int,
    browser_nonce: str,
) -> str:
    """Create single-use OAuth state bound to the user and browser."""

    raw_state = secrets.token_urlsafe(32)

    digest = _browser_bound_state_digest(raw_state, browser_nonce)

    expires_at = (
        datetime.now(UTC)
        + timedelta(minutes=GOOGLE_OAUTH_STATE_TTL_MINUTES)
    )

    database_session.add(
        GoogleOAuthState(
            user_account_id=user_account_id,
            state_digest=digest,
            expires_at=expires_at,
        )
    )

    database_session.commit()

    return raw_state


def consume_google_oauth_state(
    *,
    database_session: Session,
    raw_state: str,
    browser_nonce: str,
) -> int:
    """Atomically claim an unexpired state for its initiating browser."""
    if not raw_state or not browser_nonce:
        raise GoogleReconnectRequired("Google OAuth state or browser cookie is missing")

    now = datetime.now(UTC)
    user_account_id = database_session.execute(
        update(GoogleOAuthState)
        .where(
            GoogleOAuthState.state_digest
            == _browser_bound_state_digest(raw_state, browser_nonce),
            GoogleOAuthState.used_at.is_(None),
            GoogleOAuthState.expires_at > now,
        )
        .values(used_at=now)
        .returning(GoogleOAuthState.user_account_id)
    ).scalar_one_or_none()
    if user_account_id is None:
        raise GoogleReconnectRequired("Google OAuth state is invalid, expired, or used")

    # Commit before contacting Google so another request cannot claim this state.
    database_session.commit()
    return user_account_id


async def refresh_google_access_token(
    *,
    database_session: Session,
    subject: str,
    client: httpx.AsyncClient | None = None,
) -> str:
    connection = get_user_google_connection(
        database_session=database_session,
        subject=subject,
    )

    client_id = (
        os.getenv("GOOGLE_OAUTH_CLIENT_ID")
        or ""
    ).strip()

    client_secret = (
        os.getenv("GOOGLE_OAUTH_CLIENT_SECRET")
        or ""
    ).strip()

    if not client_id or not client_secret:
        raise GoogleOAuthConfigurationError(
            "Google OAuth client configuration is unavailable"
        )

    refresh_token = decrypt_refresh_token(
        connection.encrypted_refresh_token
    )

    owns_client = client is None

    if client is None:
        client = httpx.AsyncClient(
            timeout=httpx.Timeout(15.0)
        )

    try:
        response = await client.post(
            GOOGLE_TOKEN_ENDPOINT,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
    except (
        httpx.TimeoutException,
        httpx.NetworkError,
        httpx.RemoteProtocolError,
    ) as error:
        raise GoogleOAuthError(
            "Google authorization service is unavailable"
        ) from error
    finally:
        if owns_client:
            await client.aclose()

    if response.status_code != 200:
        error_name = ""

        try:
            payload = response.json()
            error_name = str(
                payload.get("error") or ""
            )
        except ValueError:
            pass

        if error_name in {"invalid_client", "unauthorized_client"}:
            raise GoogleOAuthConfigurationError(
                "Google OAuth client configuration was rejected"
            )

        if error_name == "invalid_grant":
            connection.is_active = False
            database_session.commit()

            raise GoogleReconnectRequired(
                "Google account authorization has expired or been revoked"
            )

    try:
        payload = response.json()
        access_token = str(
            payload.get("access_token") or ""
        ).strip()
    except ValueError as error:
        raise GoogleOAuthError(
            "Google authorization service returned an invalid response"
        ) from error

    if not access_token:
        raise GoogleOAuthError(
            "Google authorization service did not return an access token"
        )

    return access_token


async def exchange_google_authorization_code(
    *,
    authorization_code: str,
    redirect_uri: str,
    client: httpx.AsyncClient | None = None,
) -> dict[str, object]:
    """Exchange a short-lived Google authorization code server-side."""

    client_id = (
        os.getenv("GOOGLE_OAUTH_CLIENT_ID")
        or ""
    ).strip()

    client_secret = (
        os.getenv("GOOGLE_OAUTH_CLIENT_SECRET")
        or ""
    ).strip()

    if not client_id or not client_secret:
        raise GoogleOAuthConfigurationError(
            "Google OAuth client configuration is unavailable"
        )

    if not authorization_code.strip():
        raise GoogleReconnectRequired(
            "Google authorization code is required"
        )

    owns_client = client is None

    if client is None:
        client = httpx.AsyncClient(
            timeout=httpx.Timeout(15.0)
        )

    try:
        response = await client.post(
            GOOGLE_TOKEN_ENDPOINT,
            data={
                "code": authorization_code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
    except (
        httpx.TimeoutException,
        httpx.NetworkError,
        httpx.RemoteProtocolError,
    ) as error:
        raise GoogleOAuthError(
            "Google authorization service is unavailable"
        ) from error
    finally:
        if owns_client:
            await client.aclose()

    if response.status_code != 200:
        raise GoogleReconnectRequired(
            "Google authorization could not be completed"
        )

    try:
        payload = response.json()
    except ValueError as error:
        raise GoogleOAuthError(
            "Google authorization service returned an invalid response"
        ) from error

    refresh_token = str(
        payload.get("refresh_token") or ""
    ).strip()

    if not refresh_token:
        raise GoogleReconnectRequired(
            "Google did not provide offline access; reconnect Google"
        )

    scope_value = str(
        payload.get("scope") or ""
    ).strip()

    scopes = [
        scope
        for scope in scope_value.split()
        if scope
    ]

    return {
        "refresh_token": refresh_token,
        "scopes": scopes,
    }
