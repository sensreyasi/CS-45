from unittest.mock import AsyncMock, Mock, patch

import pytest
from fastapi.testclient import TestClient

from app.api.files import get_storage_service
from app.database.connection import get_db
from app.main import app
from app.services.async_upload_service import QueueIngestionResult


@pytest.mark.parametrize(
    ("job_status", "duplicate", "expected_http"),
    [
        ("received", True, 202),
        ("queued", True, 202),
        ("running", True, 202),
        ("processing", True, 202),
        ("completed", True, 200),
        ("completed_with_errors", True, 200),
        ("queued", False, 202),
    ],
)
def test_duplicate_upload_http_status(
    job_status, duplicate, expected_http
):
    checksum = "a" * 64
    job_id = "11111111-1111-1111-1111-111111111111"

    original_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = lambda: Mock()
    app.dependency_overrides[get_storage_service] = lambda: Mock()

    try:
        with (
            patch(
                "app.api.files.validate_uploaded_file",
                new_callable=AsyncMock,
            ) as validate,
            patch(
                "app.api.files.store_secure_raw_upload",
                new_callable=AsyncMock,
            ) as store,
            patch(
                "app.api.files.create_and_queue_ingestion",
                return_value=QueueIngestionResult(
                    job_id=job_id,
                    status=job_status,
                    duplicate=duplicate,
                ),
            ),
        ):
            validate.return_value = {
                "sha256": checksum,
                "size_bytes": 5,
            }
            store.return_value = {
                "sha256": checksum,
                "size_bytes": 5,
                "original_filename": "sample.csv",
                "storage_reference": "raw/sample.csv",
            }

            with TestClient(app) as client:
                response = client.post(
                    "/api/files/upload",
                    headers={
                        "Authorization":
                        "Bearer admin-local-test-token"
                    },
                    files={
                        "file": (
                            "sample.csv",
                            b"dummy",
                            "text/csv",
                        )
                    },
                )

        assert response.status_code == expected_http
        assert response.json()["job_id"] == job_id
        if duplicate:
            assert response.json()["status"] == job_status
            assert response.json()["message"] == (
                "Identical ingestion already exists"
            )
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(original_overrides)
