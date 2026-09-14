from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.database.connection import SessionLocal
from app.main import app
from app.services.database_service import (
    create_dataset,
    create_file_asset,
    create_ingestion_job,
    save_rejected_records,
)


client = TestClient(app)

TEST_JOB_ID = "11111111-1111-1111-1111-111111111111"


def test_get_ingestion_status():
    job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="completed",
        total_records=8,
        accepted_records=4,
        rejected_records=4,
    )

    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=job,
    ):
        response = client.get(
            f"/api/v1/ingestions/{TEST_JOB_ID}"
        )

    assert response.status_code == 200
    assert response.json() == {
        "job_id": TEST_JOB_ID,
        "status": "completed",
        "processed_records": 8,
        "accepted_records": 4,
        "rejected_records": 4,
    }


def test_get_missing_ingestion_returns_404():
    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=None,
    ):
        response = client.get(
            f"/api/v1/ingestions/{TEST_JOB_ID}"
        )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Ingestion job not found"
    }


def test_get_rejections_with_pagination_and_stable_order():
    job_id = str(uuid4())
    dataset_id = None

    try:
        with SessionLocal() as database_session:
            dataset = create_dataset(
                database_session=database_session,
                name="Rejection API Test",
                description=(
                    "Temporary rejection API test data"
                ),
            )

            dataset_id = dataset.id

            file_asset = create_file_asset(
                database_session=database_session,
                dataset_id=dataset.id,
                original_filename="rejections.csv",
                stored_filename="test/rejections.csv",
                file_size=100,
                checksum_sha256="a" * 64,
            )

            create_ingestion_job(
                database_session=database_session,
                job_id=job_id,
                file_id=file_asset.id,
                status="received",
            )

            save_rejected_records(
                database_session=database_session,
                job_id=job_id,
                records=[
                    {
                        "row_number": 3,
                        "record_data": {
                            "variant_id": "rs3"
                        },
                        "error_reason": "Third error",
                    },
                    {
                        "row_number": 1,
                        "record_data": {
                            "variant_id": "rs1"
                        },
                        "error_reason": "First error",
                    },
                    {
                        "row_number": 2,
                        "record_data": {
                            "variant_id": "rs2"
                        },
                        "error_reason": "Second error",
                    },
                ],
            )

        response = client.get(
            (
                f"/api/v1/ingestions/{job_id}/rejections"
                "?limit=2&offset=1"
            )
        )

        assert response.status_code == 200

        assert response.json() == {
            "job_id": job_id,
            "total": 3,
            "limit": 2,
            "offset": 1,
            "rejections": [
                {
                    "record_index": 2,
                    "source_line": None,
                    "field_path": None,
                    "reason_code": "VALIDATION_ERROR",
                    "message": "Second error",
                },
                {
                    "record_index": 3,
                    "source_line": None,
                    "field_path": None,
                    "reason_code": "VALIDATION_ERROR",
                    "message": "Third error",
                },
            ],
        }

    finally:
        if dataset_id is not None:
            with SessionLocal() as database_session:
                dataset = database_session.get(
                    __import__(
                        "app.models.database_models",
                        fromlist=["Dataset"],
                    ).Dataset,
                    dataset_id,
                )

                if dataset is not None:
                    database_session.delete(dataset)
                    database_session.commit()


def test_get_rejections_missing_job_returns_404():
    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=None,
    ):
        response = client.get(
            (
                f"/api/v1/ingestions/"
                f"{TEST_JOB_ID}/rejections"
            )
        )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Ingestion job not found"
    }


def test_rejection_pagination_rejects_invalid_limit():
    response = client.get(
        (
            f"/api/v1/ingestions/"
            f"{TEST_JOB_ID}/rejections?limit=0"
        )
    )

    assert response.status_code == 422


def test_retry_refuses_running_job():
    job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="running",
    )

    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=job,
    ):
        response = client.post(
            f"/api/v1/ingestions/{TEST_JOB_ID}/retry"
        )

    assert response.status_code == 409
    assert response.json() == {
        "detail": "Ingestion job is already running"
    }


def test_retry_failed_job_queues_job_id():
    job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="failed",
    )

    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=job,
    ), patch(
        "app.api.ingestions.process_ingestion_job.delay"
    ) as queue_task:
        response = client.post(
            f"/api/v1/ingestions/{TEST_JOB_ID}/retry"
        )

    assert response.status_code == 200
    assert response.json() == {
        "job_id": TEST_JOB_ID,
        "status": "queued",
        "message": "Ingestion retry queued",
    }

    queue_task.assert_called_once_with(TEST_JOB_ID)


def test_retry_queue_failure_returns_503():
    job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="failed",
    )

    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=job,
    ), patch(
        "app.api.ingestions.process_ingestion_job.delay",
        side_effect=RuntimeError("broker unavailable"),
    ):
        response = client.post(
            f"/api/v1/ingestions/{TEST_JOB_ID}/retry"
        )

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Ingestion queue is unavailable"
    }


def test_retry_missing_job_returns_404():
    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=None,
    ):
        response = client.post(
            f"/api/v1/ingestions/{TEST_JOB_ID}/retry"
        )

    assert response.status_code == 404
    assert response.json() == {
        "detail": "Ingestion job not found"
    }


def test_openapi_documents_ingestion_responses():
    paths = app.openapi()["paths"]

    status_responses = paths[
        "/api/v1/ingestions/{job_id}"
    ]["get"]["responses"]

    rejection_responses = paths[
        "/api/v1/ingestions/{job_id}/rejections"
    ]["get"]["responses"]

    retry_responses = paths[
        "/api/v1/ingestions/{job_id}/retry"
    ]["post"]["responses"]

    assert {
        "200",
        "404",
        "422",
    }.issubset(status_responses)

    assert {
        "200",
        "404",
        "422",
    }.issubset(rejection_responses)

    assert {
        "200",
        "404",
        "409",
        "422",
        "503",
    }.issubset(retry_responses)