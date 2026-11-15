# ruff: noqa: B008

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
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
    GoogleOAuthConfigurationError,
    GoogleOAuthError,
    GoogleReconnectRequired,
    encrypt_refresh_token,
    exchange_google_authorization_code,
)

router = APIRouter(
    prefix="/api/auth/google",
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
