from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, call, patch

import pytest

from app.tasks.ingestion_tasks import (
    _create_batch_writer,
    _detect_source_format,
    process_ingestion_job,
)

TEST_JOB_ID = "11111111-1111-1111-1111-111111111111"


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

@pytest.mark.parametrize(
    (
        "filename",
        "checkpoint",
        "processed_job",
        "completed_job",
        "expected_start_batch",
        "expected_source_format",
    ),
    [
        (
            "sample.csv",
            None,
            SimpleNamespace(
                job_id=TEST_JOB_ID,
                status="processing",
                processed_records=2,
                accepted_records=2,
                rejected_records=0,
                error_count=0,
            ),
            SimpleNamespace(
                job_id=TEST_JOB_ID,
                status="completed",
                processed_records=2,
                accepted_records=2,
                rejected_records=0,
                error_count=0,
            ),
            1,
            "csv",
        ),
        (
            "sample.ndjson",
            SimpleNamespace(
                batch_number=3
            ),
            SimpleNamespace(
                job_id=TEST_JOB_ID,
                status="processing",
                processed_records=4,
                accepted_records=4,
                rejected_records=0,
                error_count=0,
            ),
            SimpleNamespace(
                job_id=TEST_JOB_ID,
                status="completed",
                processed_records=4,
                accepted_records=4,
                rejected_records=0,
                error_count=0,
            ),
            4,
            "ndjson",
        ),
        (
            "sample.json",
            None,
            SimpleNamespace(
                job_id=TEST_JOB_ID,
                status="processing",
                processed_records=3,
                accepted_records=2,
                rejected_records=1,
                error_count=1,
            ),
            SimpleNamespace(
                job_id=TEST_JOB_ID,
                status="completed_with_errors",
                processed_records=3,
                accepted_records=2,
                rejected_records=1,
                error_count=1,
            ),
            1,
            "json",
        ),
    ],
)
def test_worker_downloads_and_processes_job(
    filename,
    checkpoint,
    processed_job,
    completed_job,
    expected_start_batch,
    expected_source_format,
):
    database_session = MagicMock()
    storage_service = MagicMock()

    queued_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="queued",
        validation_config={},
        file_asset=SimpleNamespace(
            original_filename=filename,
            stored_filename=(
                f"raw/{filename}"
            ),
        ),
    )

    source_path = Path(
        f"/tmp/cs45-worker-{filename}"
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
        "_get_storage_service",
        return_value=storage_service,
    ), patch(
        "app.tasks.ingestion_tasks."
        "_download_source_file",
        return_value=source_path,
    ) as download_source, patch(
        "app.tasks.ingestion_tasks."
        "get_latest_checkpoint",
        return_value=checkpoint,
    ), patch(
        "app.tasks.ingestion_tasks."
        "update_job_status",
        return_value=queued_job,
    ) as update_status, patch(
        "app.tasks.ingestion_tasks."
        "process_file",
    ) as process_file, patch(
        "app.tasks.ingestion_tasks."
        "_write_persisted_results",
    ) as write_results, patch(
        "app.tasks.ingestion_tasks."
        "store_result_streams",
        return_value={
            "accepted_output_location": (
                f"results/{TEST_JOB_ID}/"
                "accepted.ndjson"
            ),
            "rejected_output_location": (
                f"results/{TEST_JOB_ID}/"
                "rejected.ndjson"
            ),
        },
    ) as store_results, patch(
        "app.tasks.ingestion_tasks."
        "complete_job",
        return_value=completed_job,
    ) as complete_job:
        result = process_ingestion_job(
            TEST_JOB_ID
        )

    download_source.assert_called_once_with(
        storage_service=storage_service,
        storage_reference=f"raw/{filename}",
        original_filename=filename,
    )

    process_file.assert_called_once()

    process_arguments = (
        process_file.call_args.kwargs
    )

    assert (
        process_arguments["file_location"]
        == source_path
    )
    assert (
        process_arguments["source_format"]
        == expected_source_format
    )
    assert (
        process_arguments["start_batch"]
        == expected_start_batch
    )
    assert process_arguments["validator"] is not None
    assert isinstance(
        process_arguments["validation_config"],
        dict,
    )

    update_status.assert_called_once_with(
        database_session=database_session,
        job_id=TEST_JOB_ID,
        status="processing",
    )

    write_results.assert_called_once()
    store_results.assert_called_once()

    complete_job.assert_called_once_with(
        database_session=database_session,
        job_id=TEST_JOB_ID,
        total_records=(
            processed_job.processed_records
        ),
        accepted_count=(
            processed_job.accepted_records
        ),
        rejected_count=(
            processed_job.rejected_records
        ),
        accepted_output_location=(
            f"results/{TEST_JOB_ID}/"
            "accepted.ndjson"
        ),
        rejected_output_location=(
            f"results/{TEST_JOB_ID}/"
            "rejected.ndjson"
        ),
        status=completed_job.status,
    )

    assert result == {
        "job_id": TEST_JOB_ID,
        "status": completed_job.status,
        "processed_records": (
            completed_job.processed_records
        ),
        "accepted_records": (
            completed_job.accepted_records
        ),
        "rejected_records": (
            completed_job.rejected_records
        ),
        "error_count": (
            completed_job.error_count
        ),
    }

    database_session.close.assert_called_once()


def test_worker_failure_returns_safe_message():
    database_session = MagicMock()
    storage_service = MagicMock()

    queued_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="queued",
        validation_config={},
        file_asset=SimpleNamespace(
            original_filename="sample.csv",
            stored_filename="raw/sample.csv",
        ),
    )

    source_path = Path(
        "/tmp/cs45-worker-failure.csv"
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
            error_message=(
                "Worker processing failed"
            ),
        ),
    ]

    database_session.rollback.assert_called()
    database_session.close.assert_called_once()


def test_detect_json_zst_source_format():
    assert (
        _detect_source_format(
            "dataset.json.zst"
        )
        == "json_zst"
    )


def test_detect_uppercase_json_zst_source_format():
    assert (
        _detect_source_format(
            "DATASET.JSON.ZST"
        )
        == "json_zst"
    )


def test_prepare_json_zst_processing_source(
    tmp_path,
):
    import zstandard

    from app.tasks.ingestion_tasks import (
        _prepare_processing_source,
    )

    expected = (
        b'[{"sample_id":"ANK-001","value":42}]'
    )

    compressed_source = (
        tmp_path / "client.json.zst"
    )

    compressed_source.write_bytes(
        zstandard.ZstdCompressor().compress(
            expected
        )
    )

    with _prepare_processing_source(
        compressed_source,
        "json_zst",
    ) as (
        processing_path,
        processing_format,
    ):
        temporary_path = processing_path

        assert processing_format == "json"
        assert processing_path.exists()
        assert (
            processing_path.read_bytes()
            == expected
        )

    assert temporary_path.exists() is False

    # The downloaded compressed source belongs to
    # the worker and must not be deleted here.
    assert compressed_source.exists()


def test_prepare_regular_processing_source(
    tmp_path,
):
    from app.tasks.ingestion_tasks import (
        _prepare_processing_source,
    )

    source = tmp_path / "client.json"

    source.write_text(
        '[{"value":1}]',
        encoding="utf-8",
    )

    with _prepare_processing_source(
        source,
        "json",
    ) as (
        processing_path,
        processing_format,
    ):
        assert processing_path == source
        assert processing_format == "json"

    assert source.exists()


def test_prepare_corrupt_json_zst_fails_safely(
    tmp_path,
):
    from app.services.zstd_json_service import (
        ZstdInputError,
    )
    from app.tasks.ingestion_tasks import (
        _prepare_processing_source,
    )

    source = tmp_path / "corrupt.json.zst"

    source.write_bytes(
        b"not-valid-zstandard"
    )

    with pytest.raises(
        ZstdInputError,
    ), _prepare_processing_source(
        source,
        "json_zst",
    ):
        pass

    assert source.exists()


def test_prepare_json_zst_enforces_worker_limit(
    tmp_path,
    monkeypatch,
):
    import zstandard

    from app.services.zstd_json_service import (
        ZstdDecompressedLimitError,
    )
    from app.tasks import ingestion_tasks

    source = tmp_path / "oversized.json.zst"

    source.write_bytes(
        zstandard.ZstdCompressor().compress(
            b'{"payload":"'
            + (b"x" * 500)
            + b'"}'
        )
    )

    monkeypatch.setattr(
        ingestion_tasks,
        "MAX_DECOMPRESSED_SIZE_BYTES",
        100,
    )

    with pytest.raises(
        ZstdDecompressedLimitError,
    ), ingestion_tasks._prepare_processing_source(
        source,
        "json_zst",
    ):
        pass

    assert source.exists()


@pytest.mark.parametrize(
    ("filename", "target_kind", "processor_name"),
    [
        ("sample.csv", "gene_summary", "process_raw_results_csv"),
        ("sample.tsv", "gwas_summary", "process_scientific_tsv"),
    ],
)
def test_typed_worker_finalizes_without_generic_processing(
    filename, target_kind, processor_name, tmp_path
):
    worker = "app.tasks.ingestion_tasks."
    source_path = tmp_path / filename
    source_path.touch()
    queued_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="queued",
        target_profile_version_id="profile-version",
        file_asset=SimpleNamespace(
            original_filename=filename, stored_filename=f"raw/{filename}"
        ),
    )
    processed_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="processing",
        processed_records=2,
        accepted_records=2,
        rejected_records=0,
        skipped_records=0,
        error_count=0,
    )
    completed_job = SimpleNamespace(
        **{**vars(processed_job), "status": "completed"}
    )

    with (
        patch(worker + "SessionLocal"),
        patch(worker + "get_ingestion_job", side_effect=[queued_job, processed_job]),
        patch(worker + "_get_storage_service"),
        patch(worker + "_download_source_file", return_value=source_path),
        patch(worker + "get_latest_checkpoint", return_value=None),
        patch(worker + "update_job_status"),
        patch(worker + "emit_ingestion_audit_event"),
        patch(worker + "TargetProfileRepository") as profile_repository,
        patch(worker + processor_name) as typed_processor,
        patch(worker + "process_file") as generic_processor,
        patch(worker + "_write_persisted_results"),
        patch(
            worker + "store_result_streams",
            return_value={
                "accepted_output_location": "results/accepted.ndjson",
                "rejected_output_location": "results/rejected.ndjson",
            },
        ),
        patch(worker + "complete_job", return_value=completed_job) as complete_job,
    ):
        profile_repository.return_value.get_job_version.return_value = SimpleNamespace(
            target_kind=target_kind, extraction_config={}
        )
        result = process_ingestion_job(TEST_JOB_ID)

    typed_processor.assert_called_once()
    generic_processor.assert_not_called()
    complete_job.assert_called_once()
    assert complete_job.call_args.kwargs["status"] == "completed"
    assert result["status"] == "completed"
    assert result["accepted_records"] == 2
