from pathlib import Path
from types import SimpleNamespace
from unittest.mock import ANY, MagicMock, call, patch

import pytest

from app.tasks.ingestion_tasks import (
    _create_batch_writer,
    _detect_source_format,
    process_ingestion_job,
)


TEST_JOB_ID = "11111111-1111-1111-1111-111111111111"


@pytest.mark.parametrize(
    ("filename", "expected_format"),
    [
        ("sample.csv", "csv"),
        ("sample.json", "json"),
        ("sample.ndjson", "ndjson"),
    ],
)
def test_detect_source_format(
    filename,
    expected_format,
):
    assert (
        _detect_source_format(filename)
        == expected_format
    )


def test_detect_source_format_rejects_unsupported():
    with pytest.raises(ValueError):
        _detect_source_format("sample.txt")


def test_batch_writer_maps_and_commits_records():
    database_session = MagicMock()

    accepted_batch = [
        {
            "record_index": 1,
            "source_line": 2,
            "payload": {
                "variant_id": "rs1",
            },
            "parse_errors": [],
        }
    ]

    rejected_batch = [
        {
            "record_index": 2,
            "source_line": 3,
            "payload": {
                "variant_id": "rs2",
            },
            "errors": [
                {
                    "field_path": "position",
                    "reason_code": "INVALID_TYPE",
                    "message": (
                        "Value must be an integer"
                    ),
                }
            ],
        }
    ]

    with patch(
        "app.tasks.ingestion_tasks."
        "commit_ingestion_batch"
    ) as commit_batch:
        writer = _create_batch_writer(
            database_session
        )

        writer(
            TEST_JOB_ID,
            1,
            accepted_batch,
            rejected_batch,
        )

    commit_batch.assert_called_once_with(
        database_session=database_session,
        job_id=TEST_JOB_ID,
        batch_number=1,
        last_record_index=2,
        last_source_line=3,
        accepted_records=[
            {
                "record_index": 1,
                "source_line": 2,
                "record_data": {
                    "variant_id": "rs1",
                },
            }
        ],
        rejected_records=[
            {
                "record_index": 2,
                "source_line": 3,
                "record_data": {
                    "variant_id": "rs2",
                },
                "errors": [
                    {
                        "field_path": "position",
                        "reason_code": (
                            "INVALID_TYPE"
                        ),
                        "message": (
                            "Value must be "
                            "an integer"
                        ),
                        "value_preview": None,
                    }
                ],
            }
        ],
    )


def test_batch_writer_wraps_non_dict_payload():
    database_session = MagicMock()

    rejected_batch = [
        {
            "record_index": 1,
            "source_line": 1,
            "payload": ["unexpected"],
            "errors": [
                {
                    "field_path": None,
                    "reason_code": (
                        "UNSUPPORTED_STRUCTURE"
                    ),
                    "message": (
                        "Record must be an object"
                    ),
                }
            ],
        }
    ]

    with patch(
        "app.tasks.ingestion_tasks."
        "commit_ingestion_batch"
    ) as commit_batch:
        writer = _create_batch_writer(
            database_session
        )

        writer(
            TEST_JOB_ID,
            1,
            [],
            rejected_batch,
        )

    rejected_records = (
        commit_batch.call_args.kwargs[
            "rejected_records"
        ]
    )

    assert rejected_records[0][
        "record_data"
    ] == {
        "value": ["unexpected"],
    }


def test_worker_missing_job_returns_safe_failure():
    database_session = MagicMock()

    with patch(
        "app.tasks.ingestion_tasks.SessionLocal",
        return_value=database_session,
    ), patch(
        "app.tasks.ingestion_tasks."
        "get_ingestion_job",
        return_value=None,
    ):
        result = process_ingestion_job(
            TEST_JOB_ID
        )

    assert result == {
        "job_id": TEST_JOB_ID,
        "status": "failed",
        "message": "Ingestion job not found",
    }

    database_session.close.assert_called_once()


def test_worker_does_not_restart_completed_job():
    database_session = MagicMock()

    completed_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="completed",
        processed_records=10,
        accepted_records=8,
        rejected_records=2,
        error_count=2,
    )

    with patch(
        "app.tasks.ingestion_tasks.SessionLocal",
        return_value=database_session,
    ), patch(
        "app.tasks.ingestion_tasks."
        "get_ingestion_job",
        return_value=completed_job,
    ), patch(
        "app.tasks.ingestion_tasks.process_file"
    ) as process_file:
        result = process_ingestion_job(
            TEST_JOB_ID
        )

    process_file.assert_not_called()

    assert result == {
        "job_id": TEST_JOB_ID,
        "status": "completed",
        "processed_records": 10,
        "accepted_records": 8,
        "rejected_records": 2,
        "error_count": 2,
    }

    database_session.close.assert_called_once()


def test_worker_refuses_failed_job_without_retry():
    database_session = MagicMock()

    failed_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="failed",
    )

    with patch(
        "app.tasks.ingestion_tasks.SessionLocal",
        return_value=database_session,
    ), patch(
        "app.tasks.ingestion_tasks."
        "get_ingestion_job",
        return_value=failed_job,
    ), patch(
        "app.tasks.ingestion_tasks.process_file"
    ) as process_file:
        result = process_ingestion_job(
            TEST_JOB_ID
        )

    process_file.assert_not_called()

    assert result == {
        "job_id": TEST_JOB_ID,
        "status": "failed",
        "message": (
            "Ingestion job must be "
            "retried before processing"
        ),
    }


def test_worker_processes_queued_job():
    database_session = MagicMock()

    queued_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="queued",
        validation_config={},
        file_asset=SimpleNamespace(
            original_filename="sample.csv",
            stored_filename="raw/sample.csv",
        ),
    )

    processed_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="processing",
        processed_records=2,
        accepted_records=2,
        rejected_records=0,
        error_count=0,
    )

    completed_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="completed",
        processed_records=2,
        accepted_records=2,
        rejected_records=0,
        error_count=0,
    )

    with patch(
        "app.tasks.ingestion_tasks.SessionLocal",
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
        "_resolve_local_file_path",
        return_value=Path(
            "/tmp/sample.csv"
        ),
    ), patch(
        "app.tasks.ingestion_tasks."
        "get_latest_checkpoint",
        return_value=None,
    ), patch(
        "app.tasks.ingestion_tasks."
        "update_job_status",
        side_effect=[
            queued_job,
            completed_job,
        ],
    ) as update_status, patch(
        "app.tasks.ingestion_tasks."
        "process_file"
    ) as process_file:
        result = process_ingestion_job(
            TEST_JOB_ID
        )

    process_file.assert_called_once_with(
        file_location=Path(
            "/tmp/sample.csv"
        ),
        source_format="csv",
        job_id=TEST_JOB_ID,
        validation_config=None,
        validator=None,
        batch_writer=ANY,
        checkpoint_callback=None,
        batch_size=1000,
        start_batch=1,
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
            status="completed",
        ),
    ]

    assert result == {
        "job_id": TEST_JOB_ID,
        "status": "completed",
        "processed_records": 2,
        "accepted_records": 2,
        "rejected_records": 0,
        "error_count": 0,
    }


def test_worker_resumes_after_latest_checkpoint():
    database_session = MagicMock()

    queued_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="queued",
        validation_config={},
        file_asset=SimpleNamespace(
            original_filename="sample.ndjson",
            stored_filename=(
                "raw/sample.ndjson"
            ),
        ),
    )

    processed_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="processing",
        processed_records=4,
        accepted_records=4,
        rejected_records=0,
        error_count=0,
    )

    completed_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="completed",
        processed_records=4,
        accepted_records=4,
        rejected_records=0,
        error_count=0,
    )

    checkpoint = SimpleNamespace(
        batch_number=3
    )

    with patch(
        "app.tasks.ingestion_tasks.SessionLocal",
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
        "_resolve_local_file_path",
        return_value=Path(
            "/tmp/sample.ndjson"
        ),
    ), patch(
        "app.tasks.ingestion_tasks."
        "get_latest_checkpoint",
        return_value=checkpoint,
    ), patch(
        "app.tasks.ingestion_tasks."
        "update_job_status",
        side_effect=[
            queued_job,
            completed_job,
        ],
    ), patch(
        "app.tasks.ingestion_tasks."
        "process_file"
    ) as process_file:
        process_ingestion_job(
            TEST_JOB_ID
        )

    assert (
        process_file.call_args.kwargs[
            "start_batch"
        ]
        == 4
    )

    assert (
        process_file.call_args.kwargs[
            "source_format"
        ]
        == "ndjson"
    )


def test_worker_completes_with_errors():
    database_session = MagicMock()

    queued_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="queued",
        validation_config={},
        file_asset=SimpleNamespace(
            original_filename="sample.json",
            stored_filename="raw/sample.json",
        ),
    )

    processed_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="processing",
        processed_records=3,
        accepted_records=2,
        rejected_records=1,
        error_count=1,
    )

    completed_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="completed_with_errors",
        processed_records=3,
        accepted_records=2,
        rejected_records=1,
        error_count=1,
    )

    with patch(
        "app.tasks.ingestion_tasks.SessionLocal",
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
        "_resolve_local_file_path",
        return_value=Path(
            "/tmp/sample.json"
        ),
    ), patch(
        "app.tasks.ingestion_tasks."
        "get_latest_checkpoint",
        return_value=None,
    ), patch(
        "app.tasks.ingestion_tasks."
        "update_job_status",
        side_effect=[
            queued_job,
            completed_job,
        ],
    ) as update_status, patch(
        "app.tasks.ingestion_tasks."
        "process_file"
    ):
        result = process_ingestion_job(
            TEST_JOB_ID
        )

    assert (
        update_status.call_args_list[-1]
        == call(
            database_session=database_session,
            job_id=TEST_JOB_ID,
            status="completed_with_errors",
        )
    )

    assert (
        result["status"]
        == "completed_with_errors"
    )


def test_worker_failure_returns_safe_message():
    database_session = MagicMock()

    queued_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="queued",
        validation_config={},
        file_asset=SimpleNamespace(
            original_filename="sample.csv",
            stored_filename="raw/sample.csv",
        ),
    )

    with patch(
        "app.tasks.ingestion_tasks.SessionLocal",
        return_value=database_session,
    ), patch(
        "app.tasks.ingestion_tasks."
        "get_ingestion_job",
        return_value=queued_job,
    ), patch(
        "app.tasks.ingestion_tasks."
        "_resolve_local_file_path",
        return_value=Path(
            "/tmp/sample.csv"
        ),
    ), patch(
        "app.tasks.ingestion_tasks."
        "get_latest_checkpoint",
        return_value=None,
    ), patch(
        "app.tasks.ingestion_tasks."
        "update_job_status"
    ) as update_status, patch(
        "app.tasks.ingestion_tasks."
        "process_file",
        side_effect=RuntimeError(
            "private internal error"
        ),
    ):
        result = process_ingestion_job(
            TEST_JOB_ID
        )

    assert result == {
        "job_id": TEST_JOB_ID,
        "status": "failed",
        "message": "Worker processing failed",
    }

    assert (
        "private internal error"
        not in str(result)
    )

    assert update_status.call_args_list[-1] == call(
        database_session=database_session,
        job_id=TEST_JOB_ID,
        status="failed",
        error_message="Worker processing failed",
    )

    database_session.rollback.assert_called()
    database_session.close.assert_called_once()