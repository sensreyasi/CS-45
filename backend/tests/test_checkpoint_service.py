from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select

from app.database.connection import SessionLocal
from app.models.database_models import (
    Dataset,
    IngestionJob,
    JobCheckpoint,
)
from app.services.checkpoint_service import (
    get_latest_checkpoint,
    prepare_job_retry,
    save_checkpoint,
    set_job_result_locations,
    update_job_progress,
    update_job_status,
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
    """Delete a test dataset and all dependent test records."""

    database_session.rollback()
    database_session.execute(
        delete(Dataset).where(Dataset.id == dataset_id)
    )
    database_session.commit()


def create_test_job(database_session):
    """Create a dataset, file, and ingestion job for one test."""

    content = (
        f"checkpoint-service-test-{uuid4()}".encode()
    )
    checksum = sha256(content).hexdigest()

    dataset = create_dataset(
        database_session=database_session,
        name=f"Checkpoint Test {uuid4()}",
        description="Checkpoint service test dataset",
    )

    file_asset = create_file_asset(
        database_session=database_session,
        dataset_id=dataset.id,
        original_filename="checkpoint-test.csv",
        stored_filename=(
            f"temporary/checkpoint-test-{uuid4()}.csv"
        ),
        file_size=len(content),
        checksum_sha256=checksum,
    )

    ingestion_job = create_ingestion_job(
        database_session=database_session,
        job_id=str(uuid4()),
        file_id=file_asset.id,
    )

    return dataset.id, str(ingestion_job.job_id)


def test_checkpoint_is_idempotent_and_updates_job():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        checkpoint = save_checkpoint(
            database_session=database_session,
            job_id=job_id,
            batch_number=1,
            last_record_index=3,
            last_source_line=4,
            processed_records=3,
            accepted_records=2,
            rejected_records=1,
            error_count=2,
        )

        repeated_checkpoint = save_checkpoint(
            database_session=database_session,
            job_id=job_id,
            batch_number=1,
            last_record_index=3,
            last_source_line=4,
            processed_records=3,
            accepted_records=2,
            rejected_records=1,
            error_count=2,
        )

        assert repeated_checkpoint.id == checkpoint.id

        checkpoint_count = database_session.scalar(
            select(func.count(JobCheckpoint.id)).where(
                JobCheckpoint.job_id == job_id
            )
        )

        assert checkpoint_count == 1

        ingestion_job = database_session.get(
            IngestionJob,
            job_id,
        )

        assert ingestion_job.processed_records == 3
        assert ingestion_job.accepted_records == 2
        assert ingestion_job.rejected_records == 1
        assert ingestion_job.error_count == 2
        assert ingestion_job.current_batch == 1

        latest_checkpoint = get_latest_checkpoint(
            database_session=database_session,
            job_id=job_id,
        )

        assert latest_checkpoint is not None
        assert latest_checkpoint.id == checkpoint.id
        assert latest_checkpoint.batch_number == 1

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_checkpoint_batches_must_be_sequential():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        save_checkpoint(
            database_session=database_session,
            job_id=job_id,
            batch_number=1,
            last_record_index=2,
            last_source_line=3,
            processed_records=2,
            accepted_records=2,
            rejected_records=0,
            error_count=0,
        )

        with pytest.raises(
            ValueError,
            match="Expected checkpoint batch 2, received 3",
        ):
            save_checkpoint(
                database_session=database_session,
                job_id=job_id,
                batch_number=3,
                last_record_index=5,
                last_source_line=6,
                processed_records=5,
                accepted_records=4,
                rejected_records=1,
                error_count=1,
            )

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_conflicting_checkpoint_replay_is_rejected():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        save_checkpoint(
            database_session=database_session,
            job_id=job_id,
            batch_number=1,
            last_record_index=2,
            last_source_line=3,
            processed_records=2,
            accepted_records=1,
            rejected_records=1,
            error_count=1,
        )

        with pytest.raises(
            ValueError,
            match=(
                "Checkpoint already exists with different values"
            ),
        ):
            save_checkpoint(
                database_session=database_session,
                job_id=job_id,
                batch_number=1,
                last_record_index=2,
                last_source_line=3,
                processed_records=2,
                accepted_records=2,
                rejected_records=0,
                error_count=0,
            )

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_checkpoint_cumulative_counts_cannot_decrease():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        save_checkpoint(
            database_session=database_session,
            job_id=job_id,
            batch_number=1,
            last_record_index=5,
            last_source_line=6,
            processed_records=5,
            accepted_records=4,
            rejected_records=1,
            error_count=1,
        )

        with pytest.raises(
            ValueError,
            match="processed_records cannot decrease",
        ):
            save_checkpoint(
                database_session=database_session,
                job_id=job_id,
                batch_number=2,
                last_record_index=6,
                last_source_line=7,
                processed_records=4,
                accepted_records=3,
                rejected_records=1,
                error_count=1,
            )

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_retry_preserves_latest_checkpoint():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        update_job_status(
            database_session=database_session,
            job_id=job_id,
            status="running",
        )

        saved_checkpoint = save_checkpoint(
            database_session=database_session,
            job_id=job_id,
            batch_number=1,
            last_record_index=4,
            last_source_line=5,
            processed_records=4,
            accepted_records=3,
            rejected_records=1,
            error_count=2,
        )

        failed_job = update_job_status(
            database_session=database_session,
            job_id=job_id,
            status="failed",
            error_message="Simulated worker interruption",
        )

        assert failed_job.status == "failed"
        assert failed_job.completed_at is not None
        assert (
            failed_job.error_message
            == "Simulated worker interruption"
        )

        retry_job = prepare_job_retry(
            database_session=database_session,
            job_id=job_id,
        )

        assert retry_job.status == "queued"
        assert retry_job.retry_count == 1
        assert retry_job.current_batch == 1
        assert retry_job.processed_records == 4
        assert retry_job.accepted_records == 3
        assert retry_job.rejected_records == 1
        assert retry_job.error_count == 2
        assert retry_job.completed_at is None
        assert retry_job.error_message is None

        latest_checkpoint = get_latest_checkpoint(
            database_session=database_session,
            job_id=job_id,
        )

        assert latest_checkpoint is not None
        assert latest_checkpoint.id == saved_checkpoint.id
        assert latest_checkpoint.batch_number == 1
        assert latest_checkpoint.last_record_index == 4

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_job_progress_status_and_result_locations():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        processing_job = update_job_status(
            database_session=database_session,
            job_id=job_id,
            status="processing",
        )

        assert processing_job.status == "processing"
        assert processing_job.started_at is not None

        progress_job = update_job_progress(
            database_session=database_session,
            job_id=job_id,
            processed_records=4,
            accepted_records=3,
            rejected_records=1,
            error_count=2,
            current_batch=1,
        )

        assert progress_job.processed_records == 4
        assert progress_job.accepted_records == 3
        assert progress_job.rejected_records == 1
        assert progress_job.error_count == 2
        assert progress_job.current_batch == 1

        result_job = set_job_result_locations(
            database_session=database_session,
            job_id=job_id,
            accepted_output_location=(
                "results/test-job/accepted.ndjson"
            ),
            rejected_output_location=(
                "results/test-job/rejected.ndjson"
            ),
        )

        assert (
            result_job.accepted_output_location
            == "results/test-job/accepted.ndjson"
        )
        assert (
            result_job.rejected_output_location
            == "results/test-job/rejected.ndjson"
        )

        completed_job = update_job_status(
            database_session=database_session,
            job_id=job_id,
            status="completed_with_errors",
        )

        assert completed_job.status == "completed_with_errors"
        assert completed_job.completed_at is not None
        assert completed_job.error_message is None

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_retry_preserves_validation_config_and_job_identity():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        original_job = database_session.get(
            IngestionJob,
            job_id,
        )

        assert original_job is not None

        original_config = {
            "week9_test_configuration": "config-A",
            "required_columns": [
                "variant_id",
                "chromosome",
                "position",
                "p_value",
            ],
        }

        original_job.validation_config = dict(
            original_config
        )

        database_session.add(original_job)
        database_session.commit()
        database_session.refresh(original_job)

        original_file_id = original_job.file_id

        failed_job = update_job_status(
            database_session=database_session,
            job_id=job_id,
            status="failed",
            error_message="Week 9 retry test",
        )

        assert failed_job.status == "failed"
        assert (
            failed_job.validation_config
            == original_config
        )

        retry_job = prepare_job_retry(
            database_session=database_session,
            job_id=job_id,
        )

        assert str(retry_job.job_id) == job_id
        assert retry_job.file_id == original_file_id
        assert retry_job.status == "queued"
        assert retry_job.retry_count == 1

        assert (
            retry_job.validation_config
            == original_config
        )

        job_count = database_session.scalar(
            select(
                func.count(IngestionJob.job_id)
            ).where(
                IngestionJob.file_id
                == original_file_id
            )
        )

        assert job_count == 1

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()
