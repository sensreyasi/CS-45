from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select

from app.database.connection import SessionLocal
from app.models.database_models import (
    AcceptedRecord,
    Dataset,
    IngestionJob,
    JobCheckpoint,
    RejectedRecord,
    ValidationError,
)
from app.services.batch_persistence_service import (
    commit_ingestion_batch,
)
from app.services.database_service import (
    create_dataset,
    create_file_asset,
    create_ingestion_job,
)


def remove_test_dataset(
    database_session,
    dataset_id: int,
) -> None:
    """Delete one test dataset and all dependent rows."""

    database_session.rollback()
    database_session.execute(
        delete(Dataset).where(Dataset.id == dataset_id)
    )
    database_session.commit()


def create_test_job(database_session):
    """Create the database records required for a batch test."""

    content = (
        f"batch-persistence-test-{uuid4()}".encode("utf-8")
    )
    checksum = sha256(content).hexdigest()

    dataset = create_dataset(
        database_session=database_session,
        name=f"Batch Persistence Test {uuid4()}",
        description="Atomic ingestion batch test",
    )

    file_asset = create_file_asset(
        database_session=database_session,
        dataset_id=dataset.id,
        original_filename="batch-test.ndjson",
        stored_filename=(
            f"temporary/batch-test-{uuid4()}.ndjson"
        ),
        file_size=len(content),
        checksum_sha256=checksum,
    )

    job_id = str(uuid4())

    create_ingestion_job(
        database_session=database_session,
        job_id=job_id,
        file_id=file_asset.id,
        status="processing",
    )

    return dataset.id, job_id


def accepted_record(
    row_number: int,
) -> dict:
    """Return a deterministic accepted-record fixture."""

    return {
        "row_number": row_number,
        "source_line": row_number + 1,
        "record_data": {
            "variant_id": f"rs-accepted-{row_number}",
            "position": row_number * 100,
        },
    }


def rejected_record(
    row_number: int,
    error_count: int = 1,
) -> dict:
    """Return a deterministic structured rejection fixture."""

    errors = []

    for error_number in range(
        1,
        error_count + 1,
    ):
        errors.append(
            {
                "field_path": (
                    f"field_{error_number}"
                ),
                "reason_code": (
                    f"TEST_ERROR_{error_number}"
                ),
                "message": (
                    f"Test error {error_number} "
                    f"for row {row_number}"
                ),
                "value_preview": (
                    f"invalid-{row_number}-"
                    f"{error_number}"
                ),
            }
        )

    return {
        "row_number": row_number,
        "source_line": row_number + 1,
        "record_data": {
            "variant_id": f"rs-rejected-{row_number}",
            "invalid_value": f"bad-{row_number}",
        },
        "errors": errors,
    }


def count_rows(
    database_session,
    model,
    job_id: str,
) -> int:
    """Count model rows belonging to one ingestion job."""

    count = database_session.scalar(
        select(func.count(model.id)).where(
            model.job_id == job_id
        )
    )

    return int(count or 0)


def test_batch_commit_writes_rows_errors_and_checkpoint():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        result = commit_ingestion_batch(
            database_session=database_session,
            job_id=job_id,
            batch_number=1,
            last_record_index=3,
            last_source_line=4,
            accepted_records=[
                accepted_record(1),
                accepted_record(3),
            ],
            rejected_records=[
                rejected_record(
                    row_number=2,
                    error_count=2,
                )
            ],
        )

        assert result.replayed is False
        assert result.checkpoint.batch_number == 1
        assert result.checkpoint.last_record_index == 3
        assert result.checkpoint.last_source_line == 4
        assert result.checkpoint.processed_records == 3
        assert result.checkpoint.accepted_records == 2
        assert result.checkpoint.rejected_records == 1
        assert result.checkpoint.error_count == 2

        assert [
            record.row_number
            for record in result.accepted_records
        ] == [1, 3]

        assert [
            record.row_number
            for record in result.rejected_records
        ] == [2]

        assert all(
            record.batch_number == 1
            for record in (
                result.accepted_records
                + result.rejected_records
            )
        )

        ingestion_job = database_session.get(
            IngestionJob,
            job_id,
        )

        assert ingestion_job.processed_records == 3
        assert ingestion_job.accepted_records == 2
        assert ingestion_job.rejected_records == 1
        assert ingestion_job.error_count == 2
        assert ingestion_job.current_batch == 1

        assert count_rows(
            database_session,
            AcceptedRecord,
            job_id,
        ) == 2

        assert count_rows(
            database_session,
            RejectedRecord,
            job_id,
        ) == 1

        assert count_rows(
            database_session,
            ValidationError,
            job_id,
        ) == 2

        assert count_rows(
            database_session,
            JobCheckpoint,
            job_id,
        ) == 1

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_identical_batch_replay_creates_no_duplicates():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        batch_arguments = {
            "database_session": database_session,
            "job_id": job_id,
            "batch_number": 1,
            "last_record_index": 2,
            "last_source_line": 3,
            "accepted_records": [
                accepted_record(1),
            ],
            "rejected_records": [
                rejected_record(
                    row_number=2,
                    error_count=2,
                )
            ],
        }

        first_result = commit_ingestion_batch(
            **batch_arguments
        )

        replay_result = commit_ingestion_batch(
            **batch_arguments
        )

        assert first_result.replayed is False
        assert replay_result.replayed is True
        assert (
            replay_result.checkpoint.id
            == first_result.checkpoint.id
        )

        assert count_rows(
            database_session,
            AcceptedRecord,
            job_id,
        ) == 1

        assert count_rows(
            database_session,
            RejectedRecord,
            job_id,
        ) == 1

        assert count_rows(
            database_session,
            ValidationError,
            job_id,
        ) == 2

        assert count_rows(
            database_session,
            JobCheckpoint,
            job_id,
        ) == 1

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_second_batch_updates_cumulative_counts():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        commit_ingestion_batch(
            database_session=database_session,
            job_id=job_id,
            batch_number=1,
            last_record_index=2,
            last_source_line=3,
            accepted_records=[
                accepted_record(1),
            ],
            rejected_records=[
                rejected_record(
                    row_number=2,
                    error_count=1,
                )
            ],
        )

        second_result = commit_ingestion_batch(
            database_session=database_session,
            job_id=job_id,
            batch_number=2,
            last_record_index=4,
            last_source_line=5,
            accepted_records=[
                accepted_record(3),
            ],
            rejected_records=[
                rejected_record(
                    row_number=4,
                    error_count=2,
                )
            ],
        )

        checkpoint = second_result.checkpoint

        assert second_result.replayed is False
        assert checkpoint.batch_number == 2
        assert checkpoint.processed_records == 4
        assert checkpoint.accepted_records == 2
        assert checkpoint.rejected_records == 2
        assert checkpoint.error_count == 3

        ingestion_job = database_session.get(
            IngestionJob,
            job_id,
        )

        assert ingestion_job.processed_records == 4
        assert ingestion_job.accepted_records == 2
        assert ingestion_job.rejected_records == 2
        assert ingestion_job.error_count == 3
        assert ingestion_job.current_batch == 2

        assert count_rows(
            database_session,
            JobCheckpoint,
            job_id,
        ) == 2

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_conflicting_batch_replay_is_rejected():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        commit_ingestion_batch(
            database_session=database_session,
            job_id=job_id,
            batch_number=1,
            last_record_index=1,
            last_source_line=2,
            accepted_records=[
                accepted_record(1),
            ],
            rejected_records=[],
        )

        conflicting_record = accepted_record(1)
        conflicting_record["record_data"] = {
            "variant_id": "changed-during-replay",
            "position": 999,
        }

        with pytest.raises(
            ValueError,
            match=(
                "Stored accepted record conflicts "
                "with the batch replay"
            ),
        ):
            commit_ingestion_batch(
                database_session=database_session,
                job_id=job_id,
                batch_number=1,
                last_record_index=1,
                last_source_line=2,
                accepted_records=[
                    conflicting_record,
                ],
                rejected_records=[],
            )

        assert count_rows(
            database_session,
            AcceptedRecord,
            job_id,
        ) == 1

        assert count_rows(
            database_session,
            JobCheckpoint,
            job_id,
        ) == 1

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_batch_failure_rolls_back_staged_accepted_rows():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        existing_rejection = RejectedRecord(
            job_id=job_id,
            row_number=2,
            record_data={
                "variant_id": "already-present",
                "value": "legacy",
            },
            error_reason="Existing legacy rejection",
        )

        database_session.add(existing_rejection)
        database_session.commit()

        with pytest.raises(
            ValueError,
            match=(
                "Rejected record already exists with "
                "different record_data"
            ),
        ):
            commit_ingestion_batch(
                database_session=database_session,
                job_id=job_id,
                batch_number=1,
                last_record_index=2,
                last_source_line=3,
                accepted_records=[
                    accepted_record(1),
                ],
                rejected_records=[
                    rejected_record(
                        row_number=2,
                        error_count=1,
                    )
                ],
            )

        assert count_rows(
            database_session,
            AcceptedRecord,
            job_id,
        ) == 0

        assert count_rows(
            database_session,
            RejectedRecord,
            job_id,
        ) == 1

        assert count_rows(
            database_session,
            ValidationError,
            job_id,
        ) == 0

        assert count_rows(
            database_session,
            JobCheckpoint,
            job_id,
        ) == 0

        ingestion_job = database_session.get(
            IngestionJob,
            job_id,
        )

        assert ingestion_job.processed_records == 0
        assert ingestion_job.current_batch == 0

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_batch_numbers_must_be_sequential():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        with pytest.raises(
            ValueError,
            match="Expected batch 1, received 2",
        ):
            commit_ingestion_batch(
                database_session=database_session,
                job_id=job_id,
                batch_number=2,
                last_record_index=1,
                last_source_line=2,
                accepted_records=[
                    accepted_record(1),
                ],
                rejected_records=[],
            )

        assert count_rows(
            database_session,
            AcceptedRecord,
            job_id,
        ) == 0

        assert count_rows(
            database_session,
            JobCheckpoint,
            job_id,
        ) == 0

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()
