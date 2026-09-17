from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)

ADMIN_HEADERS = {
    "Authorization": "Bearer admin-local-test-token"
}
VIEWER_HEADERS = {
    "Authorization": "Bearer viewer-local-test-token"
}


def test_upload_requires_authentication():
    response = client.post(
        "/api/files/upload",
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication required"


def test_upload_rejects_invalid_token():
    response = client.post(
        "/api/files/upload",
        headers={
            "Authorization": "Bearer invalid-token"
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == (
        "Invalid authentication credentials"
    )


def test_viewer_cannot_upload():
    response = client.post(
        "/api/files/upload",
        headers=VIEWER_HEADERS,
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Insufficient permissions"


def test_health_check():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_reject_missing_file_upload():
    response = client.post(
        "/api/files/upload",
        headers=ADMIN_HEADERS,
    )

    assert response.status_code == 422


    errors = response.json()["detail"]
    assert any(
        error["loc"][-1] == "file"
        for error in errors
    )


def test_csv_upload():
    csv_content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs123,1,12345,0.01\n"
    )

    filename = (
        f"test_data_{uuid4().hex}.csv"
    )

    with patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay"
    ) as queue_task:
        response = client.post(
            "/api/files/upload",
            headers=ADMIN_HEADERS,
            files={
                "file": (
                    filename,
                    csv_content,
                    "text/csv",
                )
            },
        )

    assert response.status_code == 202

    data = response.json()

    assert "job_id" in data
    assert data["status"] == "queued"
    assert "message" in data

    queue_task.assert_called_once()


def test_csv_upload_with_rejected_record():
    csv_content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs1001,1,12345,0.05\n"
        b"rs1002,2,hello,1.2\n"
    )

    filename = (
        f"mixed_{uuid4().hex}.csv"
    )

    with patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay"
    ) as queue_task:
        response = client.post(
            "/api/files/upload",
            headers=ADMIN_HEADERS,
            files={
                "file": (
                    filename,
                    csv_content,
                    "text/csv",
                )
            },
        )

    assert response.status_code == 202

    data = response.json()

    assert "job_id" in data
    assert data["status"] == "queued"
    assert "message" in data

    queue_task.assert_called_once()


def test_reject_non_csv_file():
    response = client.post(
        "/api/files/upload",
        headers=ADMIN_HEADERS,
        files={
            "file": (
                "test_data.txt",
                b"This is not a CSV file",
                "text/plain",
            )
        },
    )

    assert response.status_code == 400
    assert response.json() == {
        "detail": "Only CSV, JSON, and NDJSON files are allowed"
    }


def test_reject_empty_csv():
    response = client.post(
        "/api/files/upload",
        headers=ADMIN_HEADERS,
        files={
            "file": (
                "empty.csv",
                b"",
                "text/csv",
            )
        },
    )

    assert response.status_code == 400
    assert response.json() == {
        "detail": (
            "UPLOAD-004: Empty files are not allowed."
        )
    }


def test_reject_missing_required_column():
    csv_content = (
        b"variant_id,chromosome,p_value\n"
        b"rs1001,1,0.05\n"
    )

    filename = (
        f"missing_column_{uuid4().hex}.csv"
    )

    with patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay"
    ) as queue_task:
        response = client.post(
            "/api/files/upload",
            headers=ADMIN_HEADERS,
            files={
                "file": (
                    filename,
                    csv_content,
                    "text/csv",
                )
            },
        )

    assert response.status_code == 202

    data = response.json()

    assert "job_id" in data
    assert data["status"] == "queued"
    assert "message" in data

    queue_task.assert_called_once()


def test_reject_inconsistent_csv_columns():
    csv_content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs1001,1,12345\n"
    )

    filename = (
        f"invalid_{uuid4().hex}.csv"
    )

    with patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay"
    ) as queue_task:
        response = client.post(
            "/api/files/upload",
            headers=ADMIN_HEADERS,
            files={
                "file": (
                    filename,
                    csv_content,
                    "text/csv",
                )
            },
        )

    assert response.status_code == 202

    data = response.json()

    assert "job_id" in data
    assert data["status"] == "queued"
    assert "message" in data

    queue_task.assert_called_once()


def test_reject_unsupported_content_type():
    csv_content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs1001,1,12345,0.05\n"
    )

    response = client.post(
        "/api/files/upload",
        headers=ADMIN_HEADERS,
        files={
            "file": (
                "sample.csv",
                csv_content,
                "application/zip",
            )
        },
    )

    assert response.status_code == 415
    assert (
        "UPLOAD-003"
        in response.json()["detail"]
    )


def test_reject_binary_file_renamed_as_csv():
    response = client.post(
        "/api/files/upload",
        headers=ADMIN_HEADERS,
        files={
            "file": (
                "malware.csv",
                b"MZ\x00\x00\x01\x02binary-program",
                "text/csv",
            )
        },
    )

    assert response.status_code == 400
    assert response.json() == {
        "detail": (
            "UPLOAD-006: Binary content detected. "
            "File is not a valid CSV."
        )
    }


def test_reject_file_larger_than_ten_megabytes():
    oversized_content = b"a" * (
        10 * 1024 * 1024 + 1
    )

    response = client.post(
        "/api/files/upload",
        headers=ADMIN_HEADERS,
        files={
            "file": (
                "large.csv",
                oversized_content,
                "text/csv",
            )
        },
    )

    assert response.status_code == 413
    assert (
        "UPLOAD-005"
        in response.json()["detail"]
    )


def test_reject_malformed_json():
    json_content = (
        b'[{"variant_id":"rs1001",'
        b'"chromosome":"1",'
        b'"position":"12345",'
        b'"p_value":"0.05"}'
    )

    filename = (
        f"malformed_{uuid4().hex}.json"
    )

    with patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay"
    ) as queue_task:
        response = client.post(
            "/api/files/upload",
            headers=ADMIN_HEADERS,
            files={
                "file": (
                    filename,
                    json_content,
                    "application/json",
                )
            },
        )

    assert response.status_code == 202

    data = response.json()

    assert "job_id" in data
    assert data["status"] == "queued"
    assert "message" in data

    queue_task.assert_called_once()


def test_reject_top_level_json_object():
    json_content = b"""{
        "variant_id": "rs-json-1",
        "chromosome": "1",
        "position": 100,
        "p_value": 0.05
    }"""

    filename = (
        f"single_object_{uuid4().hex}.json"
    )

    with patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay"
    ) as queue_task:
        response = client.post(
            "/api/files/upload",
            headers=ADMIN_HEADERS,
            files={
                "file": (
                    filename,
                    json_content,
                    "application/json",
                )
            },
        )

    assert response.status_code == 202

    data = response.json()

    assert "job_id" in data
    assert data["status"] == "queued"
    assert "message" in data

    queue_task.assert_called_once()

def test_reject_invalid_validation_config():
    csv_content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs1001,1,100,0.05\n"
    )

    response = client.post(
        "/api/files/upload",
        headers=ADMIN_HEADERS,
        data={
            "validation_config": (
                '{"rules":{"score":'
                '{"type":"unsupported"}}}'
            )
        },
        files={
            "file": (
                "invalid_config.csv",
                csv_content,
                "text/csv",
            )
        },
    )

    assert response.status_code == 422
    assert response.json() == {
        "detail": (
            "Invalid validation configuration"
        )
    }
