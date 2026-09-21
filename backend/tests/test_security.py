import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.auth.security import (
    require_authenticated_user,
    require_role,
)

app = FastAPI()


@app.get("/authenticated")
def authenticated_endpoint(
    current_user: dict = Depends(require_authenticated_user),  # noqa: B008,
):
    return current_user


@app.get("/admin-only")
def admin_endpoint(
    current_user: dict = Depends(require_role("ADMIN")),  # noqa: B008,
):
    return current_user


client = TestClient(app)


ADMIN_HEADERS = {
    "Authorization": "Bearer admin-local-test-token"
}

VIEWER_HEADERS = {
    "Authorization": "Bearer viewer-local-test-token"
}


def test_authenticated_user_accepts_admin():
    response = client.get(
        "/authenticated",
        headers=ADMIN_HEADERS,
    )

    assert response.status_code == 200
    assert response.json()["role"] == "ADMIN"


def test_authenticated_user_accepts_viewer():
    response = client.get(
        "/authenticated",
        headers=VIEWER_HEADERS,
    )

    assert response.status_code == 200
    assert response.json()["role"] == "VIEWER"


def test_admin_role_allows_admin():
    response = client.get(
        "/admin-only",
        headers=ADMIN_HEADERS,
    )

    assert response.status_code == 200
    assert response.json()["role"] == "ADMIN"


def test_admin_role_rejects_viewer():
    response = client.get(
        "/admin-only",
        headers=VIEWER_HEADERS,
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Insufficient permissions"


def test_authenticated_endpoint_rejects_missing_token():
    response = client.get("/authenticated")

    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication required"


def test_authenticated_endpoint_rejects_invalid_token():
    response = client.get(
        "/authenticated",
        headers={"Authorization": "Bearer invalid-token"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == (
        "Invalid authentication credentials"
    )

@pytest.mark.parametrize(
    "missing_variable",
    [
        "AUTH_ADMIN_TOKEN",
        "AUTH_VIEWER_TOKEN",
    ],
)
def test_missing_role_token_fails_closed(
    monkeypatch,
    missing_variable,
):
    monkeypatch.delenv(
        missing_variable,
        raising=False,
    )

    response = client.get(
        "/authenticated",
        headers=ADMIN_HEADERS,
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": (
            "Authentication service is unavailable"
        )
    }


def test_identical_role_tokens_fail_closed(
    monkeypatch,
):
    shared_token = "shared-role-token"

    monkeypatch.setenv(
        "AUTH_ADMIN_TOKEN",
        shared_token,
    )

    monkeypatch.setenv(
        "AUTH_VIEWER_TOKEN",
        shared_token,
    )

    response = client.get(
        "/authenticated",
        headers={
            "Authorization": (
                f"Bearer {shared_token}"
            )
        },
    )

    assert response.status_code == 503
    assert response.json() == {
        "detail": (
            "Authentication service is unavailable"
        )
    }

def test_whitespace_role_token_fails_closed(
    monkeypatch,
):
    monkeypatch.setenv(
        "AUTH_ADMIN_TOKEN",
        "   ",
    )

    response = client.get(
        "/authenticated",
        headers=VIEWER_HEADERS,
    )

    assert response.status_code == 503
