# FastAPI intentionally uses dependency calls in parameter defaults.
# ruff: noqa: B008
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.auth.security import (
    require_authenticated_user,
    require_role,
)

app = FastAPI()


@app.get("/authenticated")
def authenticated_endpoint(
    current_user: dict = Depends(require_authenticated_user),
):
    return current_user


@app.get("/admin-only")
def admin_endpoint(
    current_user: dict = Depends(require_role("ADMIN")),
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