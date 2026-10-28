# FastAPI intentionally uses dependency calls in parameter defaults.
# ruff: noqa: B008

import base64
import binascii
import hashlib
import hmac
import json
import os
import secrets
import time
from collections.abc import Callable, Mapping
from typing import Any

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
)

from app.auth.authorization_contract import Principal

load_dotenv()

bearer_scheme = HTTPBearer(
    auto_error=False
)


def _authentication_required() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
        headers={
            "WWW-Authenticate": "Bearer"
        },
    )


def _invalid_credentials() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid authentication credentials",
        headers={
            "WWW-Authenticate": "Bearer"
        },
    )


def _authentication_unavailable() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Authentication service is unavailable",
    )


def _get_configured_tokens() -> tuple[str, str]:
    """
    Load and validate the legacy Week 6 role tokens.

    These remain available only as a local compatibility path while
    Week 8 JWT identities are rolled out. When AUTH_JWT_SECRET is set,
    JWT authentication is used instead.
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
        raise _authentication_unavailable()

    if secrets.compare_digest(
        admin_token,
        viewer_token,
    ):
        raise _authentication_unavailable()

    return admin_token, viewer_token


def _legacy_principal(token: str) -> Principal:
    admin_token, viewer_token = _get_configured_tokens()

    if secrets.compare_digest(
        token,
        admin_token,
    ):
        subject = (
            os.getenv(
                "AUTH_ADMIN_SUB",
                "w8-test-admin-01",
            )
            or ""
        ).strip()

        return Principal.from_verified_claims(
            {
                "sub": subject,
                "role": "ADMIN",
            }
        )

    if secrets.compare_digest(
        token,
        viewer_token,
    ):
        subject = (
            os.getenv(
                "AUTH_VIEWER_SUB",
                "w8-test-viewer-a-01",
            )
            or ""
        ).strip()

        return Principal.from_verified_claims(
            {
                "sub": subject,
                "role": "VIEWER",
            }
        )

    raise _invalid_credentials()


def _decode_base64url_json(
    encoded_value: str,
) -> Mapping[str, Any]:
    if not encoded_value:
        raise ValueError("JWT segment cannot be empty")

    padding = "=" * (
        (-len(encoded_value)) % 4
    )

    decoded = base64.urlsafe_b64decode(
        encoded_value + padding
    )

    value = json.loads(
        decoded.decode("utf-8")
    )

    if not isinstance(value, dict):
        raise TypeError("JWT segment must be an object")

    return value


def _get_jwt_secret() -> str:
    secret = (
        os.getenv("AUTH_JWT_SECRET")
        or ""
    ).strip()

    if not secret:
        raise _authentication_unavailable()

    return secret


def _validate_optional_registered_claims(
    claims: Mapping[str, Any],
) -> None:
    now = time.time()

    exp = claims.get("exp")
    if (
        not isinstance(exp, (int, float))
        or isinstance(exp, bool)
        or exp <= now
    ):
        raise ValueError(
            "JWT exp claim is missing or expired"
        )

    nbf = claims.get("nbf")
    if nbf is not None and (
        not isinstance(nbf, (int, float))
        or isinstance(nbf, bool)
        or nbf > now
    ):
        raise ValueError(
            "JWT nbf claim is invalid"
        )

    expected_issuer = (
        os.getenv("AUTH_JWT_ISSUER")
        or ""
    ).strip()

    if (
        expected_issuer
        and claims.get("iss") != expected_issuer
    ):
        raise ValueError(
            "JWT issuer is invalid"
        )

    expected_audience = (
        os.getenv("AUTH_JWT_AUDIENCE")
        or ""
    ).strip()

    if expected_audience:
        audience = claims.get("aud")

        if isinstance(audience, str):
            audience_values = {audience}
        elif isinstance(audience, list):
            audience_values = {
                item
                for item in audience
                if isinstance(item, str)
            }
        else:
            audience_values = set()

        if expected_audience not in audience_values:
            raise ValueError(
                "JWT audience is invalid"
            )


def _jwt_principal(token: str) -> Principal:
    segments = token.split(".")

    if len(segments) != 3:
        raise _invalid_credentials()

    encoded_header, encoded_claims, encoded_signature = (
        segments
    )

    try:
        header = _decode_base64url_json(
            encoded_header
        )
        claims = _decode_base64url_json(
            encoded_claims
        )

        if header.get("alg") != "HS256":
            raise ValueError(
                "Only HS256 JWTs are accepted"
            )

        signing_input = (
            f"{encoded_header}.{encoded_claims}"
            .encode("ascii")
        )

        expected_signature = hmac.new(
            _get_jwt_secret().encode("utf-8"),
            signing_input,
            hashlib.sha256,
        ).digest()

        signature_padding = "=" * (
            (-len(encoded_signature)) % 4
        )

        supplied_signature = (
            base64.urlsafe_b64decode(
                encoded_signature
                + signature_padding
            )
        )

        if not hmac.compare_digest(
            supplied_signature,
            expected_signature,
        ):
            raise ValueError(
                "JWT signature is invalid"
            )

        _validate_optional_registered_claims(
            claims
        )

        return Principal.from_verified_claims(
            claims
        )

    except HTTPException:
        raise
    except (
        ValueError,
        TypeError,
        binascii.Error,
        json.JSONDecodeError,
        UnicodeDecodeError,
    ) as error:
        raise _invalid_credentials() from error


def get_current_principal(
    credentials: (
        HTTPAuthorizationCredentials
        | None
    ) = Depends(bearer_scheme),
) -> Principal:
    """
    Authenticate one request and return its stable identity principal.

    Week 8 uses verified HS256 JWTs with sub, role and exp. The older
    role-token path remains only when AUTH_JWT_SECRET is not configured
    so existing local Week 6 workflows can migrate without a flag day.
    """

    if credentials is None:
        raise _authentication_required()

    token = credentials.credentials

    jwt_secret_configured = bool(
        (
            os.getenv("AUTH_JWT_SECRET")
            or ""
        ).strip()
    )


    if jwt_secret_configured:
        return _jwt_principal(token)

    return _legacy_principal(token)




def get_current_user(
    principal: Principal = Depends(
        get_current_principal
    ),
) -> dict:
    """
    Compatibility dependency for existing callers.

    New Week 8 code should depend on get_current_principal directly.
    """

    return {
        "sub": principal.sub,
        "role": principal.role,
        "username": principal.sub,
    }


def require_principal_role(
    required_role: str,
) -> Callable:
    """Require one global action role and return the verified principal."""

    def role_checker(
        principal: Principal = Depends(
            get_current_principal
        ),
    ) -> Principal:
        if principal.role != required_role:
            raise HTTPException(
                status_code=(
                    status.HTTP_403_FORBIDDEN
                ),
                detail=(
                    "Insufficient permissions"
                ),
            )

        return principal

    return role_checker


def require_role(
    required_role: str,
) -> Callable:
    """Compatibility role dependency returning the existing user mapping."""

    def role_checker(
        principal: Principal = Depends(
            require_principal_role(
                required_role
            )
        ),
    ) -> dict:
        return {
            "sub": principal.sub,
            "role": principal.role,
            "username": principal.sub,
        }

    return role_checker


def require_authenticated_user(
    current_user: dict = Depends(
        get_current_user
    ),
) -> dict:
    """Require a valid ADMIN or VIEWER identity."""

    return current_user
