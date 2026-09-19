from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import pytest

from app.schemas.validation_config import (
    default_scientific_validation_config,
)
from app.services.async_upload_service import (
    _duplicate_upload_lock,
    _get_source_format,
    create_and_queue_ingestion,
)


@pytest.fixture(autouse=True)
def isolate_unit_tests_from_postgres_advisory_lock():
    # These mock-only tests exercise intake behavior without a live database.
    # The lock itself is tested separately with a mocked engine below.
    with patch(
        "app.services.async_upload_service._duplicate_upload_lock",
        return_value=nullcontext(),
    ):
        yield


@pytest.mark.parametrize(
    (
        "filename",
        "expected_format",
    ),
    [
        ("sample.csv", "csv"),
        ("sample.json", "json"),
        ("sample.ndjson", "ndjson"),
    ],
)
def test_get_source_format(
    filename,
    expected_format,
):
    assert (
        _get_source_format(filename)
        == expected_format
    )


def test_get_source_format_rejects_unsupported_file():
    with pytest.raises(
        ValueError,
        match=(
            "Unsupported ingestion source format"
        ),
    ):
        _get_source_format(
            "sample.txt"
        )


def test_create_and_queue_ingestion_records_provenance():
    database_session = Mock()

    expected_validation_config = (
        default_scientific_validation_config()
        .model_dump(mode="json")
    )

    with patch(
        "app.services.async_upload_service."
        "_find_existing_dataset",
        return_value=None,
    ), patch(
        "app.services.async_upload_service."
        "_find_dataset_version",
        return_value=None,
    ), patch(
        "app.services.async_upload_service."
        "create_dataset",
        return_value=SimpleNamespace(
            id=10
        ),
    ) as create_dataset, patch(
        "app.services.async_upload_service."
        "create_file_asset",
        return_value=SimpleNamespace(
            id=20
        ),
    ) as create_file_asset, patch(
        "app.services.async_upload_service."
        "create_dataset_version",
        return_value=SimpleNamespace(
            id=30
        ),
    ) as create_dataset_version, patch(
        "app.services.async_upload_service."
        "attach_file_provenance",
    ) as attach_file_provenance, patch(
        "app.services.async_upload_service."
        "create_ingestion_job",
    ) as create_job, patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay",
    ) as queue_task:
        result = create_and_queue_ingestion(
            database_session=database_session,
            original_filename="sample.json",
            stored_filename=(
                "raw/sample.json"
            ),
            file_size=123,
            checksum_sha256="a" * 64,
        )

    assert result.status == "queued"
    assert result.duplicate is False

    job_id = result.job_id

    create_dataset.assert_called_once_with(
        database_session=database_session,
        name="sample",
        description=(
            "Automatically created from "
            "an uploaded JSON file"
        ),
    )

    create_file_asset.assert_called_once_with(
        database_session=database_session,
        dataset_id=10,
        original_filename="sample.json",
        stored_filename="raw/sample.json",
        file_size=123,
        checksum_sha256="a" * 64,
    )

    create_dataset_version.assert_called_once_with(
        database_session=database_session,
        dataset_id=10,
        checksum_sha256="a" * 64,
    )

    attach_file_provenance.assert_called_once_with(
        database_session=database_session,
        file_id=20,
        dataset_version_id=30,
        source_format="json",
        parser_version="json-v1",
        storage_reference="raw/sample.json",
    )

    create_job.assert_called_once_with(
        database_session=database_session,
        job_id=job_id,
        file_id=20,
        status="queued",
        validation_config=(
            expected_validation_config
        ),
    )

    queue_task.assert_called_once_with(
        job_id
    )


def test_queue_failure_marks_job_failed():
    database_session = Mock()

    with patch(
        "app.services.async_upload_service."
        "_find_existing_dataset",
        return_value=None,
    ), patch(
        "app.services.async_upload_service."
        "_find_dataset_version",
        return_value=None,
    ), patch(
        "app.services.async_upload_service."
        "create_dataset",
        return_value=SimpleNamespace(
            id=10
        ),
    ), patch(
        "app.services.async_upload_service."
        "create_file_asset",
        return_value=SimpleNamespace(
            id=20
        ),
    ), patch(
        "app.services.async_upload_service."
        "create_dataset_version",
        return_value=SimpleNamespace(
            id=30
        ),
    ), patch(
        "app.services.async_upload_service."
        "attach_file_provenance",
    ), patch(
        "app.services.async_upload_service."
        "create_ingestion_job",
    ), patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay",
        side_effect=RuntimeError(
            "broker unavailable"
        ),
    ), patch(
        "app.services.async_upload_service."
        "fail_job",
    ) as fail_job:
        with pytest.raises(
            RuntimeError,
            match="broker unavailable",
        ):
            create_and_queue_ingestion(
                database_session=(
                    database_session
                ),
                original_filename=(
                    "sample.ndjson"
                ),
                stored_filename=(
                    "raw/sample.ndjson"
                ),
                file_size=123,
                checksum_sha256="a" * 64,
            )

    fail_job.assert_called_once()

    assert (
        fail_job.call_args.kwargs[
            "error_message"
        ]
        == "Queue submission failed"
    )


def test_duplicate_upload_reuses_completed_job():
    database_session = Mock()
    storage_service = Mock()

    existing_dataset = SimpleNamespace(
        id=10
    )

    existing_job = SimpleNamespace(
        job_id=(
            "11111111-1111-1111-1111-111111111111"
        ),
        status="completed",
    )

    with patch(
        "app.services.async_upload_service."
        "_find_existing_dataset",
        return_value=existing_dataset,
    ), patch(
        "app.services.async_upload_service."
        "_find_completed_duplicate_job",
        return_value=existing_job,
    ), patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay",
    ) as queue_task:
        result = create_and_queue_ingestion(
            database_session=database_session,
            original_filename="sample.json",
            stored_filename="raw/new-upload.json",
            file_size=123,
            checksum_sha256="a" * 64,
            storage_service=storage_service,
        )

    assert result.job_id == str(
        existing_job.job_id
    )
    assert result.status == "completed"
    assert result.duplicate is True

    storage_service.delete_object.assert_called_once_with(
        "raw/new-upload.json"
    )

    queue_task.assert_not_called()


@pytest.mark.parametrize(
    "status",
    ["received", "queued", "running", "processing"],
)
def test_duplicate_upload_reuses_an_in_progress_job(status):
    database_session = Mock()
    storage_service = Mock()
    existing_job = SimpleNamespace(
        job_id="22222222-2222-2222-2222-222222222222",
        status=status,
    )

    with patch(
        "app.services.async_upload_service._find_existing_dataset",
        return_value=SimpleNamespace(id=10),
    ), patch(
        "app.services.async_upload_service._find_completed_duplicate_job",
        return_value=None,
    ), patch(
        "app.services.async_upload_service._find_pending_duplicate_job",
        return_value=existing_job,
    ) as find_pending, patch(
        "app.services.async_upload_service.process_ingestion_job.delay",
    ) as enqueue:
        result = create_and_queue_ingestion(
            database_session=database_session,
            original_filename="sample.csv",
            stored_filename="raw/new-upload.csv",
            file_size=123,
            checksum_sha256="a" * 64,
            storage_service=storage_service,
        )

    assert result.job_id == existing_job.job_id
    assert result.status == status
    assert result.duplicate is True
    find_pending.assert_called_once_with(
        database_session=database_session,
        dataset_id=10,
        checksum_sha256="a" * 64,
    )
    storage_service.delete_object.assert_called_once_with(
        "raw/new-upload.csv"
    )
    enqueue.assert_not_called()


def test_duplicate_upload_lock_serializes_normalized_identity():
    connection = MagicMock()
    mock_engine = MagicMock()
    mock_engine.connect.return_value.__enter__.return_value = connection

    with patch(
        "app.services.async_upload_service.engine", mock_engine
    ):
        with _duplicate_upload_lock(" Sample   Data ", "A" * 64):
            assert connection.rollback.call_count == 0

        with _duplicate_upload_lock("sample data", "a" * 64):
            pass

        with _duplicate_upload_lock("sample data", "b" * 64):
            pass

    calls = connection.execute.call_args_list
    assert len(calls) == 3
    assert all(
        "pg_advisory_xact_lock" in str(call.args[0])
        for call in calls
    )
    first_key = calls[0].args[1]["lock_key"]
    assert first_key == calls[1].args[1]["lock_key"]
    assert first_key != calls[2].args[1]["lock_key"]
    assert connection.rollback.call_count == 3


def test_duplicate_upload_lock_releases_on_error():
    connection = MagicMock()
    mock_engine = MagicMock()
    mock_engine.connect.return_value.__enter__.return_value = connection

    with patch(
        "app.services.async_upload_service.engine", mock_engine
    ):
        with pytest.raises(RuntimeError, match="setup failed"):
            with _duplicate_upload_lock("sample", "a" * 64):
                raise RuntimeError("setup failed")

    connection.rollback.assert_called_once()
