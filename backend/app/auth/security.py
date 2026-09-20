# FastAPI intentionally uses dependency calls in parameter defaults.
# ruff: noqa: B008

import os
import secrets
from collections.abc import Callable

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)

load_dotenv()

bearer_scheme = HTTPBearer(
    auto_error=False
)


def _get_configured_tokens() -> tuple[str, str]:
    """
    Load and validate the configured role tokens.

    Authentication fails closed when either token is
    missing or when both roles use the same token.
    """

    admin_token = (
        os.getenv("AUTH_ADMIN_TOKEN")
        or ""
    ).strip()

    viewer_token = (
        os.getenv("AUTH_VIEWER_TOKEN")
        or ""
    ).strip()

    if not admin_token or not viewer_token:
        raise HTTPException(
            status_code=(
                status.HTTP_503_SERVICE_UNAVAILABLE
            ),
            detail=(
                "Authentication service is unavailable"
            ),
        )

    if secrets.compare_digest(
        admin_token,
        viewer_token,
    ):
        raise HTTPException(
            status_code=(
                status.HTTP_503_SERVICE_UNAVAILABLE
            ),
            detail=(
                "Authentication service is unavailable"
            ),
        )

    return admin_token, viewer_token


def get_current_user(
    credentials: (
        HTTPAuthorizationCredentials
        | None
    ) = Depends(bearer_scheme),
) -> dict:
    """Authenticate a user using a configured bearer token."""

    if credentials is None:
        raise HTTPException(
            status_code=(
                status.HTTP_401_UNAUTHORIZED
            ),
            detail="Authentication required",
            headers={
                "WWW-Authenticate": "Bearer"
            },
        )

    token = credentials.credentials

    admin_token, viewer_token = (
        _get_configured_tokens()
    )

    if secrets.compare_digest(
        token,
        admin_token,
    ):
        return {
            "role": "ADMIN",
            "username": "admin",
        }

    if secrets.compare_digest(
        token,
        viewer_token,
    ):
        return {
            "role": "VIEWER",
            "username": "viewer",
        }

    raise HTTPException(
        status_code=(
            status.HTTP_401_UNAUTHORIZED
        ),
        detail=(
            "Invalid authentication credentials"
        ),
        headers={
            "WWW-Authenticate": "Bearer"
        },
    )


def require_role(
    required_role: str,
) -> Callable:
    """Create a dependency requiring a specific user role."""

    def role_checker(
        current_user: dict = Depends(
            get_current_user
        ),
    ) -> dict:
        if (
            current_user["role"]
            != required_role
        ):
            raise HTTPException(
                status_code=(
                    status.HTTP_403_FORBIDDEN
                ),
                detail=(
                    "Insufficient permissions"
                ),
            )

        return current_user

    return role_checker


def require_authenticated_user(
    current_user: dict = Depends(
        get_current_user
    ),
) -> dict:
    """Require a valid ADMIN or VIEWER user."""

    return current_user
