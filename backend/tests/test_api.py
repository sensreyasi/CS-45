from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app
from app.services.dataset_permission_service import (
    SqlAlchemyDatasetScopeReader,
)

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


def test_ndjson_octet_stream_upload_is_accepted():
    ndjson_content = (
        b'{"variant_id":"rs1","chromosome":"1",'
        b'"position":100,"p_value":0.05}\n'
        b'{"variant_id":"rs2","chromosome":"2",'
        b'"position":200,"p_value":0.01}\n'
    )

    filename = (
        f"octet_stream_{uuid4().hex}.ndjson"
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
                    ndjson_content,
                    "application/octet-stream",
                )
            },
        )

    assert response.status_code == 202
    assert response.json()["status"] == "queued"
    queue_task.assert_called_once()


def test_ndjson_octet_stream_rejects_invalid_content():
    response = client.post(
        "/api/files/upload",
        headers=ADMIN_HEADERS,
        files={
            "file": (
                "invalid-fallback.ndjson",
                b'{"variant_id":}\n',
                "application/octet-stream",
            )
        },
    )

    assert response.status_code == 400
    assert (
        "UPLOAD-012"
        in response.json()["detail"]
    )


def test_octet_stream_unsupported_extension_is_rejected():
    response = client.post(
        "/api/files/upload",
        headers=ADMIN_HEADERS,
        files={
            "file": (
                "payload.bin",
                b'{"variant_id":"rs1"}\n',
                "application/octet-stream",
            )
        },
    )

    assert response.status_code == 400
    assert response.json() == {
        "detail": "Only CSV, TSV, JSON, and NDJSON files are allowed"
    }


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
        "detail": "Only CSV, TSV, JSON, and NDJSON files are allowed"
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


def test_reject_file_larger_than_ten_megabytes(monkeypatch):
    monkeypatch.setattr(
        "app.services.file_security.MAX_FILE_SIZE",
        10 * 1024 * 1024,
    )
    monkeypatch.setattr(
        "app.services.file_security.MAX_FILE_SIZE_MB",
        10,
    )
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


def test_upload_passes_verified_principal_sub_to_scoped_workflow():
    csv_content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs-api,1,12345,0.01\n"
    )

    filename = (
        f"principal_scope_{uuid4().hex}.csv"
    )

    token = ADMIN_HEADERS[
        "Authorization"
    ].removeprefix("Bearer ")

    schema_version_id = uuid4()

    storage_metadata = {
        "original_filename": filename,
        "storage_reference": (
            "raw/api-principal-test.csv"
        ),
        "size_bytes": len(csv_content),
        "sha256": sha256(
            csv_content
        ).hexdigest(),
    }

    queue_result = SimpleNamespace(
        job_id=(
            "11111111-1111-1111-1111-111111111111"
        ),
        status="queued",
        duplicate=False,
    )

    with patch(
        "app.api.files.store_secure_raw_upload",
        new_callable=AsyncMock,
        return_value=storage_metadata,
    ), patch(
        "app.api.files.create_and_queue_ingestion_scoped",
        new_callable=AsyncMock,
        return_value=queue_result,
    ) as scoped_queue:
        response = client.post(
            "/api/files/upload",
            headers=ADMIN_HEADERS,
            data={
                "schema_configuration_version_id": (
                    str(schema_version_id)
                )
            },
            files={
                "file": (
                    filename,
                    csv_content,
                    "text/csv",
                )
            },
        )

    assert response.status_code == 202

    scoped_queue.assert_awaited_once()

    kwargs = scoped_queue.await_args.kwargs

    assert (
        kwargs["schema_configuration_version_id"]
        == schema_version_id
    )

    assert isinstance(kwargs["subject"], str)
    assert kwargs["subject"]
    assert kwargs["subject"] != token

    assert isinstance(
        kwargs["scope_reader"],
        SqlAlchemyDatasetScopeReader,
    )


def test_tsv_upload():
    tsv_content = (
        b"variant_id\tchromosome\tposition\tp_value\n"
        b"rs-tsv-api\t1\t12345\t0.01\n"
    )

    filename = (
        f"tsv_api_{uuid4().hex}.tsv"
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
                    tsv_content,
                    "text/tab-separated-values",
                )
            },
        )

    assert response.status_code == 202

    data = response.json()

    assert "job_id" in data
    assert data["status"] == "queued"
    assert data["message"] == "Ingestion queued"

    queue_task.assert_called_once()
