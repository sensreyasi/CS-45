# FastAPI intentionally uses dependency calls in parameter defaults.
# ruff: noqa: B008
import os
import secrets
from collections.abc import Callable

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

load_dotenv()

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    """Authenticate a user using a configured bearer token."""

    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials

    admin_token = os.getenv("AUTH_ADMIN_TOKEN")
    viewer_token = os.getenv("AUTH_VIEWER_TOKEN")

    if admin_token and secrets.compare_digest(token, admin_token):
        return {
            "role": "ADMIN",
            "username": "admin",
        }

    if viewer_token and secrets.compare_digest(token, viewer_token):
        return {
            "role": "VIEWER",
            "username": "viewer",
        }

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid authentication credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def require_role(required_role: str) -> Callable:
    """Create a dependency requiring a specific user role."""

    def role_checker(
        current_user: dict = Depends(get_current_user),
    ) -> dict:
        if current_user["role"] != required_role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )

        return current_user



    return role_checker


def require_authenticated_user(
    current_user: dict = Depends(get_current_user),
) -> dict:
    """Require a valid authenticated ADMIN or VIEWER user."""
    return current_user
