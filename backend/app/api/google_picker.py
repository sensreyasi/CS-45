# ruff: noqa: B008

from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth.authorization_contract import Principal
from app.auth.security import get_current_principal
from app.database.connection import get_db
from app.services.google_oauth_service import (
    GoogleOAuthConfigurationError,
    GoogleOAuthError,
    GoogleReconnectRequired,
    refresh_google_access_token,
)

router = APIRouter(
    prefix="/api/v1/google-picker",
    tags=["Google Picker"],
)


@router.get("/config")
def get_google_picker_config(
    _principal: Principal = Depends(get_current_principal),
) -> dict:
    api_key = (os.getenv("GOOGLE_PICKER_API_KEY") or "").strip()
    app_id = (os.getenv("GOOGLE_PICKER_APP_ID") or "").strip()
    client_id = (os.getenv("GOOGLE_OAUTH_CLIENT_ID") or "").strip()

    if not api_key or not app_id or not client_id:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "GOOGLE_PICKER_UNAVAILABLE",
                "message": "Google Picker configuration is unavailable.",
            },
        )

    return {
        "api_key": api_key,
        "app_id": app_id,
        "oauth_client_id": client_id,
        "token_endpoint": "/api/v1/google-picker/token",
    }


@router.get("/token")
async def get_google_picker_access_token(
    database_session: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> dict:
    try:
        access_token = await refresh_google_access_token(
            database_session=database_session,
            subject=principal.sub,
        )

    except GoogleReconnectRequired as error:
        raise HTTPException(
            status_code=401,
            detail={
                "code": "GOOGLE_RECONNECT_REQUIRED",
                "message": (
                    "Connect or reconnect your Google account "
                    "before opening Google Picker."
                ),
            },
        ) from error

    except (
        GoogleOAuthConfigurationError,
        GoogleOAuthError,
    ) as error:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "GOOGLE_AUTH_UNAVAILABLE",
                "message": "Google authorization is temporarily unavailable.",
            },
        ) from error

    return {
        "access_token": access_token,
        "token_type": "Bearer",
    }
