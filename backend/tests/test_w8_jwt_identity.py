import base64
import hashlib
import hmac
import json
import time

import pytest
from fastapi import HTTPException

from app.auth.security import _jwt_principal


def _segment(value):
    encoded = base64.urlsafe_b64encode(
        json.dumps(
            value,
            separators=(",", ":"),
        ).encode("utf-8")
    ).decode("ascii")

    return encoded.rstrip("=")


def _token(
    secret,
    claims,
    header=None,
):
    encoded_header = _segment(
        header
        or {
            "alg": "HS256",
            "typ": "JWT",
        }
    )
    encoded_claims = _segment(claims)

    signing_input = (
        f"{encoded_header}.{encoded_claims}"
        .encode("ascii")
    )

    signature = hmac.new(
        secret.encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()

    encoded_signature = (
        base64.urlsafe_b64encode(
            signature
        )
        .decode("ascii")
        .rstrip("=")
    )

    return (
        f"{encoded_header}."
        f"{encoded_claims}."
        f"{encoded_signature}"
    )


def test_verified_jwt_produces_stable_principal(
    monkeypatch,
):
    secret = "week8-test-signing-secret"

    monkeypatch.setenv(
        "AUTH_JWT_SECRET",
        secret,
    )

    token = _token(
        secret,
        {
            "sub": "w8-test-viewer-a-01",
            "role": "VIEWER",
            "exp": time.time() + 300,
        },
    )

    principal = _jwt_principal(token)

    assert (
        principal.sub
        == "w8-test-viewer-a-01"
    )
    assert principal.role == "VIEWER"


@pytest.mark.parametrize(
    "claims",
    [
        {
            "role": "VIEWER",
            "exp": time.time() + 300,
        },
        {
            "sub": "viewer-a",
            "exp": time.time() + 300,
        },
        {
            "sub": "viewer-a",
            "role": "VIEWER",
            "exp": time.time() - 1,
        },
    ],
)
def test_invalid_jwt_claims_return_401(
    monkeypatch,
    claims,
):
    secret = "week8-test-signing-secret"

    monkeypatch.setenv(
        "AUTH_JWT_SECRET",
        secret,
    )

    with pytest.raises(
        HTTPException
    ) as failure:
        _jwt_principal(
            _token(
                secret,
                claims,
            )
        )

    assert failure.value.status_code == 401


def test_wrong_jwt_signature_returns_401(
    monkeypatch,
):
    monkeypatch.setenv(
        "AUTH_JWT_SECRET",
        "expected-secret",
    )

    token = _token(
        "wrong-secret",
        {
            "sub": "viewer-a",
            "role": "VIEWER",
            "exp": time.time() + 300,
        },
    )

    with pytest.raises(
        HTTPException
    ) as failure:
        _jwt_principal(token)

    assert failure.value.status_code == 401


def test_unsupported_jwt_algorithm_returns_401(
    monkeypatch,
):
    secret = "week8-test-signing-secret"

    monkeypatch.setenv(
        "AUTH_JWT_SECRET",
        secret,
    )

    token = _token(
        secret,
        {
            "sub": "viewer-a",
            "role": "VIEWER",
            "exp": time.time() + 300,
        },
        header={
            "alg": "none",
            "typ": "JWT",
        },
    )

    with pytest.raises(
        HTTPException
    ) as failure:
        _jwt_principal(token)

    assert failure.value.status_code == 401
