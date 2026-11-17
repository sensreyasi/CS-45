# ruff: noqa: B008

from __future__ import annotations

import os
import secrets
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.authorization_contract import Principal
from app.auth.security import get_current_principal
from app.database.connection import get_db
from app.models.database_models import (
    GoogleOAuthConnection,
    UserAccount,
)
from app.services.google_oauth_service import (
    GOOGLE_OAUTH_STATE_TTL_MINUTES,
    GoogleOAuthConfigurationError,
    GoogleOAuthError,
    GoogleReconnectRequired,
    consume_google_oauth_state,
    create_google_oauth_state,
    encrypt_refresh_token,
    exchange_google_authorization_code,
)

router = APIRouter(
    prefix="/api/auth/google",
    tags=["Google authorization"],
)

callback_router = APIRouter(
    tags=["Google authorization"],
)


class GoogleConnectionRequest(BaseModel):
    authorization_code: str = Field(
        min_length=1,
        max_length=4096,
    )
    redirect_uri: str = Field(
        min_length=1,
        max_length=2048,
    )


def _get_account(
    db: Session,
    principal: Principal,
) -> UserAccount:
    account = (
        db.query(UserAccount)
        .filter(UserAccount.username == principal.sub)
        .first()
    )

    if account is None or not account.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated account is unavailable",
        )

    return account


GOOGLE_AUTHORIZATION_ENDPOINT = (
    "https://accounts.google.com/o/oauth2/v2/auth"
)

GOOGLE_DRIVE_SCOPE = (
    "https://www.googleapis.com/auth/drive.readonly"
)


GOOGLE_OAUTH_CALLBACK_PATH = "/oauth/google/callback"
GOOGLE_OAUTH_BROWSER_COOKIE = "cs45_google_oauth_browser"


@router.post("/authorize")
def start_google_authorization(
    request: Request,
    response: Response,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    if principal.role != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions",
        )

    account = _get_account(db, principal)

    client_id = (
        os.getenv("GOOGLE_OAUTH_CLIENT_ID")
        or ""
    ).strip()

    if not client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "GOOGLE_AUTH_UNAVAILABLE",
                "message": (
                    "Google authorization is temporarily unavailable."
                ),
            },
        )

    browser_nonce = secrets.token_urlsafe(32)
    state_value = create_google_oauth_state(
        database_session=db,
        user_account_id=account.id,
        browser_nonce=browser_nonce,
    )

    redirect_uri = str(
        request.url_for("google_oauth_callback")
    )

    authorization_url = (
        GOOGLE_AUTHORIZATION_ENDPOINT
        + "?"
        + urlencode(
            {
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": GOOGLE_DRIVE_SCOPE,
                "access_type": "offline",
                "prompt": "consent",
                "include_granted_scopes": "true",
                "state": state_value,
            }
        )
    )

    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        GOOGLE_OAUTH_BROWSER_COOKIE,
        browser_nonce,
        max_age=GOOGLE_OAUTH_STATE_TTL_MINUTES * 60,
        path=GOOGLE_OAUTH_CALLBACK_PATH,
        secure=request.url.scheme == "https",
        httponly=True,
        samesite="lax",
    )
    return {"authorization_url": authorization_url}


@callback_router.get(
    GOOGLE_OAUTH_CALLBACK_PATH,
    name="google_oauth_callback",
)
async def google_oauth_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
):
    if error or not code or not state:
        return RedirectResponse(
            url="/?google_oauth=error",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    try:
        user_account_id = consume_google_oauth_state(
            database_session=db,
            raw_state=state,
            browser_nonce=request.cookies.get(GOOGLE_OAUTH_BROWSER_COOKIE, ""),
        )

        account = (
            db.query(UserAccount)
            .filter(
                UserAccount.id == user_account_id,
                UserAccount.is_active.is_(True),
                UserAccount.role == "ADMIN",
            )
            .first()
        )

        if account is None:
            raise GoogleReconnectRequired(
                "Google OAuth account is unavailable"
            )

        redirect_uri = str(
            request.url_for("google_oauth_callback")
        )

        token_result = await exchange_google_authorization_code(
            authorization_code=code,
            redirect_uri=redirect_uri,
        )

        refresh_token = str(
            token_result["refresh_token"]
        )

        scopes = [
            str(scope)
            for scope in token_result.get("scopes", [])
        ]

        encrypted_refresh_token = encrypt_refresh_token(
            refresh_token
        )

        scope_text = " ".join(
            sorted(
                {
                    scope.strip()
                    for scope in scopes
                    if scope.strip()
                }
            )
        )

        connection = (
            db.query(GoogleOAuthConnection)
            .filter(
                GoogleOAuthConnection.user_account_id
                == account.id
            )
            .first()
        )

        if connection is None:
            connection = GoogleOAuthConnection(
                user_account_id=account.id,
                google_subject=None,
                encrypted_refresh_token=encrypted_refresh_token,
                scopes=scope_text,
                is_active=True,
            )
            db.add(connection)
        else:
            connection.encrypted_refresh_token = (
                encrypted_refresh_token
            )
            connection.scopes = scope_text
            connection.is_active = True

        db.commit()

    except (
        GoogleReconnectRequired,
        GoogleOAuthConfigurationError,
        GoogleOAuthError,
    ):
        db.rollback()
        return RedirectResponse(
            url="/?google_oauth=error",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    response = RedirectResponse(
        url="/?google_oauth=connected",
        status_code=status.HTTP_303_SEE_OTHER,
    )
    response.delete_cookie(
        GOOGLE_OAUTH_BROWSER_COOKIE,
        path=GOOGLE_OAUTH_CALLBACK_PATH,
        secure=request.url.scheme == "https",
        httponly=True,
        samesite="lax",
    )
    return response


@router.post("/connection")
async def save_google_connection(
    request: GoogleConnectionRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    account = _get_account(db, principal)

    try:
        token_result = await exchange_google_authorization_code(
            authorization_code=request.authorization_code,
            redirect_uri=request.redirect_uri,
        )
    except GoogleReconnectRequired as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "GOOGLE_RECONNECT_REQUIRED",
                "message": (
                    "Google authorization could not be completed. "
                    "Reconnect your Google account."
                ),
            },
        ) from error
    except GoogleOAuthConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "GOOGLE_AUTH_UNAVAILABLE",
                "message": (
                    "Google authorization is temporarily unavailable."
                ),
            },
        ) from error
    except GoogleOAuthError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "GOOGLE_AUTH_UNAVAILABLE",
                "message": (
                    "Google authorization is temporarily unavailable."
                ),
            },
        ) from error

    refresh_token = str(
        token_result["refresh_token"]
    )

    scopes = [
        str(scope)
        for scope in token_result.get("scopes", [])
    ]

    encrypted_refresh_token = encrypt_refresh_token(
        refresh_token
    )

    scope_text = " ".join(
        sorted(
            {
                scope.strip()
                for scope in scopes
                if scope.strip()
            }
        )
    )

    connection = (
        db.query(GoogleOAuthConnection)
        .filter(
            GoogleOAuthConnection.user_account_id
            == account.id
        )
        .first()
    )

    if connection is None:
        connection = GoogleOAuthConnection(
            user_account_id=account.id,
            google_subject=None,
            encrypted_refresh_token=encrypted_refresh_token,
            scopes=scope_text,
            is_active=True,
        )
        db.add(connection)
    else:
        connection.encrypted_refresh_token = (
            encrypted_refresh_token
        )
        connection.scopes = scope_text
        connection.is_active = True

    db.commit()

    return {
        "connected": True,
        "google_subject": connection.google_subject,
        "scopes": connection.scopes.split(),
    }


@router.get("/connection")
def get_google_connection_status(
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> dict:
    account = _get_account(db, principal)

    connection = (
        db.query(GoogleOAuthConnection)
        .filter(
            GoogleOAuthConnection.user_account_id
            == account.id
        )
        .first()
    )

    if connection is None or not connection.is_active:
        return {
            "connected": False,
            "google_subject": None,
            "scopes": [],
        }

    return {
        "connected": True,
        "google_subject": connection.google_subject,
        "scopes": connection.scopes.split(),
    }


@router.delete(
    "/connection",
    status_code=status.HTTP_204_NO_CONTENT,
)
def disconnect_google_connection(
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> None:
    account = _get_account(db, principal)

    connection = (
        db.query(GoogleOAuthConnection)
        .filter(
            GoogleOAuthConnection.user_account_id
            == account.id
        )
        .first()
    )

    if connection is not None:
        db.delete(connection)
        db.commit()
