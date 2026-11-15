from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.api.files import get_drive_submission_access_token
from app.auth.authorization_contract import Principal
from app.auth.security import get_current_principal
from app.database.connection import get_db
from app.main import app

client = TestClient(app)


def test_drive_submission_auth_failure_creates_no_records():
    db = MagicMock()

    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_principal] = lambda: Principal(
        sub="alice",
        role="ADMIN",
    )

    def fail_google_auth():
        from fastapi import HTTPException

        raise HTTPException(
            status_code=401,
            detail={
                "code": "GOOGLE_RECONNECT_REQUIRED",
                "message": (
                    "Connect or reconnect your Google account "
                    "before importing Drive files."
                ),
            },
        )

    app.dependency_overrides[
        get_drive_submission_access_token
    ] = fail_google_auth

    try:
        response = client.post(
            "/api/files/submissions/drive",
            json={
                "files": [
                    {
                        "drive_file_id": "drive-file-1",
                        "filename": "example.csv",
                        "schema_configuration_version_id": (
                            "11111111-1111-1111-1111-111111111111"
                        ),
                        "target_profile_version_id": (
                            "22222222-2222-2222-2222-222222222222"
                        ),
                    }
                ]
            },
        )

        assert response.status_code == 401
        assert response.json()["detail"]["code"] == (
            "GOOGLE_RECONNECT_REQUIRED"
        )

        db.add.assert_not_called()
        db.flush.assert_not_called()
        db.commit.assert_not_called()

    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(
            get_current_principal,
            None,
        )
        app.dependency_overrides.pop(
            get_drive_submission_access_token,
            None,
        )
