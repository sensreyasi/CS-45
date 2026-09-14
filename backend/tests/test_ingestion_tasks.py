from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.tasks.ingestion_tasks import process_ingestion_job


TEST_JOB_ID = "11111111-1111-1111-1111-111111111111"


def test_worker_missing_job_returns_safe_failure():
    database_session = MagicMock()

    with patch(
        "app.tasks.ingestion_tasks.SessionLocal",
        return_value=database_session,
    ), patch(
        "app.tasks.ingestion_tasks.get_ingestion_job",
        return_value=None,
    ):
        result = process_ingestion_job(TEST_JOB_ID)

    assert result == {
        "job_id": TEST_JOB_ID,
        "status": "failed",
        "message": "Ingestion job not found",
    }

    database_session.close.assert_called_once()


def test_worker_starts_received_job():
    database_session = MagicMock()

    received_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="received",
        file_asset=None,
    )

    running_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="running",
        file_asset=SimpleNamespace(
            original_filename="test_data.csv"
        ),
    )

    with patch(
        "app.tasks.ingestion_tasks.SessionLocal",
        return_value=database_session,
    ), patch(
        "app.tasks.ingestion_tasks.get_ingestion_job",
        return_value=received_job,
    ), patch(
        "app.tasks.ingestion_tasks.start_job",
        return_value=running_job,
    ) as start_job:
        result = process_ingestion_job(TEST_JOB_ID)

    start_job.assert_called_once_with(
        database_session=database_session,
        job_id=TEST_JOB_ID,
    )

    assert result == {
        "job_id": TEST_JOB_ID,
        "status": "running",
        "filename": "test_data.csv",
    }

    database_session.close.assert_called_once()


def test_worker_does_not_restart_completed_job():
    database_session = MagicMock()

    completed_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="completed",
        file_asset=SimpleNamespace(
            original_filename="test_data.csv"
        ),
    )

    with patch(
        "app.tasks.ingestion_tasks.SessionLocal",
        return_value=database_session,
    ), patch(
        "app.tasks.ingestion_tasks.get_ingestion_job",
        return_value=completed_job,
    ), patch(
        "app.tasks.ingestion_tasks.start_job",
    ) as start_job:
        result = process_ingestion_job(TEST_JOB_ID)

    start_job.assert_not_called()

    assert result == {
        "job_id": TEST_JOB_ID,
        "status": "completed",
        "filename": "test_data.csv",
    }

    database_session.close.assert_called_once()


def test_worker_failure_returns_safe_message():
    database_session = MagicMock()

    received_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="received",
        file_asset=None,
    )

    with patch(
        "app.tasks.ingestion_tasks.SessionLocal",
        return_value=database_session,
    ), patch(
        "app.tasks.ingestion_tasks.get_ingestion_job",
        return_value=received_job,
    ), patch(
        "app.tasks.ingestion_tasks.start_job",
        side_effect=RuntimeError(
            "private internal database error"
        ),
    ), patch(
        "app.tasks.ingestion_tasks.fail_job",
    ) as fail_job:
        result = process_ingestion_job(TEST_JOB_ID)

    assert result == {
        "job_id": TEST_JOB_ID,
        "status": "failed",
        "message": "Worker processing failed",
    }

    assert "private internal database error" not in str(
        result
    )

    fail_job.assert_called_once_with(
        database_session=database_session,
        job_id=TEST_JOB_ID,
        error_message="Worker processing failed",
    )

    database_session.rollback.assert_called_once()
    database_session.close.assert_called_once()