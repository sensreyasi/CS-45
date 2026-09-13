from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)

TEST_JOB_ID = "11111111-1111-1111-1111-111111111111"


def test_health_check():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "healthy"
    }


def test_reject_missing_file_upload():
    response = client.post("/api/files/upload")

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

    with patch(
        "app.api.files.create_and_queue_ingestion",
        return_value=TEST_JOB_ID,
    ) as queue_ingestion:
        response = client.post(
            "/api/files/upload",
            files={
                "file": (
                    "test_data.csv",
                    csv_content,
                    "text/csv",
                )
            },
        )

    assert response.status_code == 202

    assert response.json() == {
        "job_id": TEST_JOB_ID,
        "status": "queued",
        "message": "Ingestion queued",
    }

    queue_ingestion.assert_called_once()


def test_json_upload():
    json_content = (
        b"["
        b'{"variant_id":"rs123",'
        b'"chromosome":"1",'
        b'"position":12345,'
        b'"p_value":0.01}'
        b"]"
    )

    with patch(
        "app.api.files.create_and_queue_ingestion",
        return_value=TEST_JOB_ID,
    ) as queue_ingestion:
        response = client.post(
            "/api/files/upload",
            files={
                "file": (
                    "test_data.json",
                    json_content,
                    "application/json",
                )
            },
        )

    assert response.status_code == 202

    assert response.json() == {
        "job_id": TEST_JOB_ID,
        "status": "queued",
        "message": "Ingestion queued",
    }

    queue_ingestion.assert_called_once()


def test_ndjson_upload():
    ndjson_content = (
        b'{"variant_id":"rs123",'
        b'"chromosome":"1",'
        b'"position":12345,'
        b'"p_value":0.01}\n'
    )

    with patch(
        "app.api.files.create_and_queue_ingestion",
        return_value=TEST_JOB_ID,
    ) as queue_ingestion:
        response = client.post(
            "/api/files/upload",
            files={
                "file": (
                    "test_data.ndjson",
                    ndjson_content,
                    "application/x-ndjson",
                )
            },
        )

    assert response.status_code == 202

    assert response.json() == {
        "job_id": TEST_JOB_ID,
        "status": "queued",
        "message": "Ingestion queued",
    }

    queue_ingestion.assert_called_once()


def test_upload_queue_failure_returns_503():
    csv_content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs123,1,12345,0.01\n"
    )

    with patch(
        "app.api.files.create_and_queue_ingestion",
        side_effect=RuntimeError(
            "broker unavailable"
        ),
    ):
        response = client.post(
            "/api/files/upload",
            files={
                "file": (
                    "test_data.csv",
                    csv_content,
                    "text/csv",
                )
            },
        )

    assert response.status_code == 503

    assert response.json() == {
        "detail": "Ingestion queue is unavailable"
    }


def test_reject_unsupported_file_extension():
    response = client.post(
        "/api/files/upload",
        files={
            "file": (
                "test_data.txt",
                b"This is not a supported data file",
                "text/plain",
            )
        },
    )

    assert response.status_code == 400

    assert response.json() == {
        "detail": (
            "Only CSV, JSON, and NDJSON "
            "files are allowed"
        )
    }


def test_reject_empty_csv():
    response = client.post(
        "/api/files/upload",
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


def test_reject_unsupported_content_type():
    csv_content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs1001,1,12345,0.05\n"
    )

    response = client.post(
        "/api/files/upload",
        files={
            "file": (
                "sample.csv",
                csv_content,
                "application/zip",
            )
        },
    )

    assert response.status_code == 415
    assert "UPLOAD-003" in response.json()["detail"]


def test_reject_binary_file_renamed_as_csv():
    response = client.post(
        "/api/files/upload",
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
        files={
            "file": (
                "large.csv",
                oversized_content,
                "text/csv",
            )
        },
    )

    assert response.status_code == 413
    assert "UPLOAD-005" in response.json()["detail"]