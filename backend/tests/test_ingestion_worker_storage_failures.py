from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import (
    MagicMock,
    call,
    patch,
)

import pytest

from app.tasks.ingestion_tasks import (
    process_ingestion_job,
)


TEST_JOB_ID = (
    "11111111-1111-1111-1111-111111111111"
)


@pytest.fixture(autouse=True)
def mock_worker_recovery_lock():
    """Keep worker unit tests isolated from the real PostgreSQL lock."""

    @contextmanager
    def acquired_lock(_job_id):
        yield True

    with patch(
        "app.tasks.ingestion_tasks.try_job_lock",
        acquired_lock,
    ):
        yield



def _queued_job(
    storage_reference: str,
):
    return SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="queued",
        validation_config={},
        file_asset=SimpleNamespace(
            original_filename="sample.csv",
            stored_filename=storage_reference,
        ),
    )


def test_worker_handles_storage_download_failure():
    database_session = MagicMock()
    storage_service = MagicMock()

    queued_job = _queued_job(
        "raw/missing.csv"
    )

    with patch(
        "app.tasks.ingestion_tasks."
        "SessionLocal",
        return_value=database_session,
    ), patch(
        "app.tasks.ingestion_tasks."
        "get_ingestion_job",
        return_value=queued_job,
    ), patch(
        "app.tasks.ingestion_tasks."
        "_get_storage_service",
        return_value=storage_service,
    ), patch(
        "app.tasks.ingestion_tasks."
        "_download_source_file",
        side_effect=FileNotFoundError(
            "private storage failure"
        ),
    ), patch(
        "app.tasks.ingestion_tasks."
        "update_job_status",
    ) as update_status, patch(
        "app.tasks.ingestion_tasks."
        "process_file",
    ) as process_file:
        result = process_ingestion_job(
            TEST_JOB_ID
        )

    process_file.assert_not_called()

    assert result == {
        "job_id": TEST_JOB_ID,
        "status": "failed",
        "message": "Worker processing failed",
    }

    assert (
        "private storage failure"
        not in str(result)
    )

    update_status.assert_called_once_with(
        database_session=database_session,
        job_id=TEST_JOB_ID,
        status="failed",
        error_message="Worker processing failed",
    )

    database_session.rollback.assert_called()
    database_session.close.assert_called_once()


def test_worker_removes_results_when_completion_fails():
    database_session = MagicMock()
    storage_service = MagicMock()

    queued_job = _queued_job(
        "raw/sample.csv"
    )

    processed_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="processing",
        processed_records=2,
        accepted_records=1,
        rejected_records=1,
        error_count=1,
    )

    source_path = Path(
        "/tmp/cs45-completion-failure.csv"
    )

    accepted_key = (
        f"results/{TEST_JOB_ID}/accepted.ndjson"
    )
    rejected_key = (
        f"results/{TEST_JOB_ID}/rejected.ndjson"
    )

    with patch(
        "app.tasks.ingestion_tasks."
        "SessionLocal",
        return_value=database_session,
    ), patch(
        "app.tasks.ingestion_tasks."
        "get_ingestion_job",
        side_effect=[
            queued_job,
            processed_job,
        ],
    ), patch(
        "app.tasks.ingestion_tasks."
        "_get_storage_service",
        return_value=storage_service,
    ), patch(
        "app.tasks.ingestion_tasks."
        "_download_source_file",
        return_value=source_path,
    ), patch(
        "app.tasks.ingestion_tasks."
        "get_latest_checkpoint",
        return_value=None,
    ), patch(
        "app.tasks.ingestion_tasks."
        "update_job_status",
    ) as update_status, patch(
        "app.tasks.ingestion_tasks."
        "process_file",
    ), patch(
        "app.tasks.ingestion_tasks."
        "_write_persisted_results",
    ), patch(
        "app.tasks.ingestion_tasks."
        "store_result_streams",
        return_value={
            "accepted_output_location": (
                accepted_key
            ),
            "rejected_output_location": (
                rejected_key
            ),
        },
    ), patch(
        "app.tasks.ingestion_tasks."
        "complete_job",
        side_effect=RuntimeError(
            "database completion failed"
        ),
    ):
        result = process_ingestion_job(
            TEST_JOB_ID
        )

    assert result["status"] == "failed"

    storage_service.delete_object.assert_has_calls(
        [
            call(rejected_key),
            call(accepted_key),
        ]
    )

    assert update_status.call_args_list == [
        call(
            database_session=database_session,
            job_id=TEST_JOB_ID,
            status="processing",
        ),
        call(
            database_session=database_session,
            job_id=TEST_JOB_ID,
            status="failed",
            error_message="Worker processing failed",
        ),
    ]

    database_session.rollback.assert_called()
    database_session.close.assert_called_once()
