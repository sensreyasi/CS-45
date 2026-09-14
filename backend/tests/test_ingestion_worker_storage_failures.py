import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import (
    MagicMock,
    call,
    patch,
)

from app.tasks.ingestion_tasks import (
    process_ingestion_job,
)


TEST_JOB_ID = (
    "11111111-1111-1111-1111-111111111111"
)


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


def test_worker_rejects_unsafe_storage_reference():
    database_session = MagicMock()

    queued_job = _queued_job(
        "../outside.csv"
    )

    with patch.dict(
        os.environ,
        {
            "LOCAL_STORAGE_DIRECTORY": (
                "/tmp/genengine-uploads"
            )
        },
        clear=False,
    ), patch(
        "app.tasks.ingestion_tasks."
        "SessionLocal",
        return_value=database_session,
    ), patch(
        "app.tasks.ingestion_tasks."
        "get_ingestion_job",
        return_value=queued_job,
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
        "message": (
            "Worker processing failed"
        ),
    }

    update_status.assert_called_once_with(
        database_session=database_session,
        job_id=TEST_JOB_ID,
        status="failed",
        error_message=(
            "Worker processing failed"
        ),
    )

    database_session.rollback.assert_called()
    database_session.close.assert_called_once()


def test_worker_handles_missing_stored_file_safely():
    database_session = MagicMock()

    queued_job = _queued_job(
        "raw/missing.csv"
    )

    missing_path = Path(
        "/tmp/genengine-uploads/"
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
        "_resolve_local_file_path",
        return_value=missing_path,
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
        side_effect=FileNotFoundError(
            "private local source path missing"
        ),
    ):
        result = process_ingestion_job(
            TEST_JOB_ID
        )

    assert result == {
        "job_id": TEST_JOB_ID,
        "status": "failed",
        "message": (
            "Worker processing failed"
        ),
    }

    assert (
        "private local source path missing"
        not in str(result)
    )

    assert (
        update_status.call_args_list
        == [
            call(
                database_session=(
                    database_session
                ),
                job_id=TEST_JOB_ID,
                status="processing",
            ),
            call(
                database_session=(
                    database_session
                ),
                job_id=TEST_JOB_ID,
                status="failed",
                error_message=(
                    "Worker processing failed"
                ),
            ),
        ]
    )

    database_session.rollback.assert_called()
    database_session.close.assert_called_once()