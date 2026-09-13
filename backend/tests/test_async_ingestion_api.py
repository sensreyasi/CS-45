from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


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