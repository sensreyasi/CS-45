import os
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.auth.authorization_contract import Principal
from app.main import app


client = TestClient(app)


@pytest.fixture
def mock_db():
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    app.dependency_overrides[
        __import__("app.database.connection", fromlist=["get_db"]).get_db
    ] = lambda: db
    yield db
    app.dependency_overrides.pop(
        __import__("app.database.connection", fromlist=["get_db"]).get_db,
        None,
    )


def test_login_success_returns_bearer_token(mock_db, monkeypatch):
    monkeypatch.setenv("AUTH_JWT_SECRET", "test-secret-that-is-at-least-32-characters")
    mock_db.query.return_value.filter.return_value.first.return_value = (
        SimpleNamespace(
            username="testadmin",
            password_hash="hashed-password",
            role="ADMIN",
            is_active=True,
        )
    )

    with patch("app.api.auth.verify_password", return_value=True):
        response = client.post(
            "/api/auth/login",
            json={"username": "testadmin", "password": "correct-password"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 1800
    assert len(body["access_token"].split(".")) == 3


def test_login_rejects_invalid_password(mock_db):
    mock_db.query.return_value.filter.return_value.first.return_value = (
        SimpleNamespace(
            username="testadmin",
            password_hash="hashed-password",
            role="ADMIN",
            is_active=True,
        )
    )

    with patch("app.api.auth.verify_password", return_value=False):
        response = client.post(
            "/api/auth/login",
            json={"username": "testadmin", "password": "wrong-password"},
        )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid username or password"


def test_login_rejects_unknown_user(mock_db):
    response = client.post(
        "/api/auth/login",
        json={"username": "missing-user", "password": "some-password"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid username or password"


def test_login_rejects_inactive_account(mock_db):
    mock_db.query.return_value.filter.return_value.first.return_value = (
        SimpleNamespace(
            username="inactive",
            password_hash="hashed-password",
            role="VIEWER",
            is_active=False,
        )
    )

    with patch("app.api.auth.verify_password") as verify:
        response = client.post(
            "/api/auth/login",
            json={"username": "inactive", "password": "correct-password"},
        )

    assert response.status_code == 401
    verify.assert_not_called()


def test_login_rejects_when_jwt_secret_is_not_configured(mock_db, monkeypatch):
    monkeypatch.delenv("AUTH_JWT_SECRET", raising=False)
    mock_db.query.return_value.filter.return_value.first.return_value = (
        SimpleNamespace(
            username="testadmin",
            password_hash="hashed-password",
            role="ADMIN",
            is_active=True,
        )
    )

    with patch("app.api.auth.verify_password", return_value=True):
        response = client.post(
            "/api/auth/login",
            json={"username": "testadmin", "password": "correct-password"},
        )

    assert response.status_code == 503


def test_viewer_cannot_create_account():
    from app.database.connection import get_db
    from app.auth.security import get_current_principal

    db = MagicMock()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_principal] = lambda: Principal(
        sub="viewer", role="VIEWER"
    )

    try:
        response = client.post(
            "/api/auth/accounts",
            json={
                "username": "newuser",
                "password": "a-long-enough-password",
                "role": "VIEWER",
            },
        )
        assert response.status_code == 403
        db.query.assert_not_called()
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_principal, None)


def test_admin_can_create_account_and_password_is_hashed():
    from app.database.connection import get_db
    from app.auth.security import get_current_principal

    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    db.refresh.side_effect = lambda account: setattr(
        account, "created_at", None
    )

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_principal] = lambda: Principal(
        sub="admin", role="ADMIN"
    )

    try:
        with patch(
            "app.api.auth.hash_password",
            return_value="secure-hash",
        ) as hash_mock:
            response = client.post(
                "/api/auth/accounts",
                json={
                    "username": " newuser ",
                    "password": "a-long-enough-password",
                    "role": "VIEWER",
                },
            )

        assert response.status_code == 201
        assert response.json()["username"] == "newuser"
        assert response.json()["role"] == "VIEWER"
        hash_mock.assert_called_once_with("a-long-enough-password")
        created_account = db.add.call_args.args[0]
        assert created_account.password_hash == "secure-hash"
        assert created_account.password_hash != "a-long-enough-password"
        db.commit.assert_called_once()
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_principal, None)


def test_admin_cannot_create_duplicate_username():
    from app.database.connection import get_db
    from app.auth.security import get_current_principal

    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = (
        SimpleNamespace(username="existing")
    )
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_principal] = lambda: Principal(
        sub="admin", role="ADMIN"
    )

    try:
        response = client.post(
            "/api/auth/accounts",
            json={
                "username": "existing",
                "password": "a-long-enough-password",
                "role": "VIEWER",
            },
        )
        assert response.status_code == 409
        db.add.assert_not_called()
        db.commit.assert_not_called()
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_principal, None)


@pytest.mark.parametrize(
    "payload",
    [
        {"username": "", "password": "a-long-enough-password", "role": "VIEWER"},
        {"username": "user", "password": "short", "role": "VIEWER"},
        {"username": "user", "password": "a-long-enough-password", "role": "UNKNOWN"},
    ],
)
def test_account_creation_rejects_invalid_input(payload):
    from app.database.connection import get_db
    from app.auth.security import get_current_principal

    app.dependency_overrides[get_db] = lambda: MagicMock()
    app.dependency_overrides[get_current_principal] = lambda: Principal(
        sub="admin", role="ADMIN"
    )

    try:
        response = client.post("/api/auth/accounts", json=payload)
        assert response.status_code == 422
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_current_principal, None)
