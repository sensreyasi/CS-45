"""PostgreSQL-backed multi-file checkpoint isolation tests."""

from hashlib import sha256
from uuid import uuid4

from sqlalchemy import delete

from app.database.connection import SessionLocal
from app.models.database_models import Dataset
from app.services.checkpoint_service import (
    get_latest_checkpoint,
    prepare_job_retry,
    save_checkpoint,
    update_job_status,
)
from app.services.database_service import (
    create_dataset,
    create_file_asset,
    create_ingestion_job,
)


def test_retrying_file_b_does_not_change_completed_file_a():
    session = SessionLocal()
    dataset_id = None

    try:
        dataset = create_dataset(
            database_session=session,
            name=f"Pallavi Multi-file Test {uuid4()}",
            description="Two-file checkpoint recovery test",
        )
        dataset_id = dataset.id

        jobs = {}

        for filename in ("file_a.csv", "file_b.tsv"):
            content = f"{filename}-{uuid4()}".encode()

            file_asset = create_file_asset(
                database_session=session,
                dataset_id=dataset_id,
                original_filename=filename,
                stored_filename=f"temporary/{uuid4()}-{filename}",
                file_size=len(content),
                checksum_sha256=sha256(content).hexdigest(),
            )

            job = create_ingestion_job(
                database_session=session,
                job_id=str(uuid4()),
                file_id=file_asset.id,
            )
            jobs[filename] = str(job.job_id)

        file_a_job = jobs["file_a.csv"]
        file_b_job = jobs["file_b.tsv"]

        assert file_a_job != file_b_job

        # File A finishes successfully.
        update_job_status(
            database_session=session,
            job_id=file_a_job,
            status="running",
        )

        checkpoint_a = save_checkpoint(
            database_session=session,
            job_id=file_a_job,
            batch_number=1,
            last_record_index=4,
            last_source_line=5,
            processed_records=4,
            accepted_records=4,
            rejected_records=0,
            error_count=0,
        )

        update_job_status(
            database_session=session,
            job_id=file_a_job,
            status="completed",
        )

        # File B commits one batch, then fails.
        update_job_status(
            database_session=session,
            job_id=file_b_job,
            status="running",
        )

        checkpoint_b = save_checkpoint(
            database_session=session,
            job_id=file_b_job,
            batch_number=1,
            last_record_index=3,
            last_source_line=4,
            processed_records=3,
            accepted_records=2,
            rejected_records=1,
            error_count=1,
        )

        update_job_status(
            database_session=session,
            job_id=file_b_job,
            status="failed",
            error_message="Simulated interruption",
        )

        # Retry only File B.
        retry_b = prepare_job_retry(
            database_session=session,
            job_id=file_b_job,
        )

        assert retry_b.status == "queued"
        assert retry_b.retry_count == 1
        assert retry_b.processed_records == 3

        latest_b = get_latest_checkpoint(
            database_session=session,
            job_id=file_b_job,
        )

        assert latest_b.id == checkpoint_b.id
        assert latest_b.last_record_index == 3

        # File A must remain completed and unchanged.
        session.expire_all()

        from app.models.database_models import IngestionJob

        unchanged_a = session.get(IngestionJob, file_a_job)

        assert unchanged_a.status == "completed"
        assert unchanged_a.retry_count == 0
        assert unchanged_a.processed_records == 4

        latest_a = get_latest_checkpoint(
            database_session=session,
            job_id=file_a_job,
        )

        assert latest_a.id == checkpoint_a.id

    finally:
        session.rollback()

        if dataset_id is not None:
            session.execute(
                delete(Dataset).where(Dataset.id == dataset_id)
            )
            session.commit()

        session.close()


def test_committed_batch_replay_does_not_duplicate_records():
    """Verify real PostgreSQL batch persistence and idempotent replay."""
    from sqlalchemy import func, select

    from app.models.database_models import (
        AcceptedRecord,
        IngestionJob,
        JobCheckpoint,
    )
    from app.services.batch_persistence_service import (
        commit_ingestion_batch,
    )

    session = SessionLocal()
    dataset_id = None

    try:
        dataset = create_dataset(
            database_session=session,
            name=f"Pallavi Batch Replay {uuid4()}",
            description="PostgreSQL batch replay verification",
        )
        dataset_id = dataset.id

        content = f"batch-replay-{uuid4()}".encode()

        file_asset = create_file_asset(
            database_session=session,
            dataset_id=dataset_id,
            original_filename="replay-test.csv",
            stored_filename=f"temporary/{uuid4()}-replay.csv",
            file_size=len(content),
            checksum_sha256=sha256(content).hexdigest(),
        )

        job = create_ingestion_job(
            database_session=session,
            job_id=str(uuid4()),
            file_id=file_asset.id,
        )
        job_id = str(job.job_id)

        records = [
            {
                "row_number": 1,
                "source_line": 2,
                "record_data": {"gene": "BRCA1"},
            },
            {
                "row_number": 2,
                "source_line": 3,
                "record_data": {"gene": "BRCA2"},
            },
        ]

        first_result = commit_ingestion_batch(
            database_session=session,
            job_id=job_id,
            batch_number=1,
            last_record_index=2,
            last_source_line=3,
            accepted_records=records,
            rejected_records=[],
        )

        assert first_result.replayed is False
        assert first_result.checkpoint.processed_records == 2
        assert first_result.checkpoint.accepted_records == 2

        # Replaying the identical committed batch must not insert duplicates.
        replay_result = commit_ingestion_batch(
            database_session=session,
            job_id=job_id,
            batch_number=1,
            last_record_index=2,
            last_source_line=3,
            accepted_records=records,
            rejected_records=[],
        )

        assert replay_result.replayed is True
        assert replay_result.checkpoint.id == first_result.checkpoint.id

        session.expire_all()

        accepted_count = session.scalar(
            select(func.count(AcceptedRecord.id)).where(
                AcceptedRecord.job_id == job_id
            )
        )

        checkpoint_count = session.scalar(
            select(func.count(JobCheckpoint.id)).where(
                JobCheckpoint.job_id == job_id
            )
        )

        saved_job = session.get(IngestionJob, job_id)

        assert accepted_count == 2
        assert checkpoint_count == 1
        assert saved_job.processed_records == 2
        assert saved_job.accepted_records == 2
        assert saved_job.current_batch == 1

    finally:
        session.rollback()

        if dataset_id is not None:
            session.execute(
                delete(Dataset).where(Dataset.id == dataset_id)
            )
            session.commit()

        session.close()


def test_two_file_batch_failure_retry_and_isolation():
    """Verify two jobs remain independent through rollback and retry."""
    import pytest
    from sqlalchemy import func, select

    from app.models.database_models import (
        AcceptedRecord,
        IngestionJob,
        JobCheckpoint,
        RejectedRecord,
    )
    from app.services.batch_persistence_service import (
        commit_ingestion_batch,
    )

    session = SessionLocal()
    dataset_id = None

    def accepted(number):
        return {
            "row_number": number,
            "source_line": number + 1,
            "record_data": {"gene": f"GENE_{number}"},
        }

    def count(model, job_id):
        return session.scalar(
            select(func.count(model.id)).where(
                model.job_id == job_id
            )
        )

    try:
        dataset = create_dataset(
            database_session=session,
            name=f"Pallavi Recovery Test {uuid4()}",
            description="Two-file rollback and retry verification",
        )
        dataset_id = dataset.id
        jobs = {}

        for filename in ("file_a.csv", "file_b.tsv"):
            content = f"{filename}-{uuid4()}".encode()

            asset = create_file_asset(
                database_session=session,
                dataset_id=dataset_id,
                original_filename=filename,
                stored_filename=f"temporary/{uuid4()}-{filename}",
                file_size=len(content),
                checksum_sha256=sha256(content).hexdigest(),
            )

            job = create_ingestion_job(
                database_session=session,
                job_id=str(uuid4()),
                file_id=asset.id,
            )

            jobs[filename] = str(job.job_id)

        job_a = jobs["file_a.csv"]
        job_b = jobs["file_b.tsv"]

        # File A completes successfully.
        commit_ingestion_batch(
            database_session=session,
            job_id=job_a,
            batch_number=1,
            last_record_index=2,
            last_source_line=3,
            accepted_records=[accepted(1), accepted(2)],
            rejected_records=[],
        )

        update_job_status(
            database_session=session,
            job_id=job_a,
            status="completed",
        )

        # File B commits its first batch.
        update_job_status(
            database_session=session,
            job_id=job_b,
            status="running",
        )

        commit_ingestion_batch(
            database_session=session,
            job_id=job_b,
            batch_number=1,
            last_record_index=2,
            last_source_line=3,
            accepted_records=[accepted(1), accepted(2)],
            rejected_records=[],
        )

        # Create a conflict that will make batch 2 fail.
        conflict = RejectedRecord(
            job_id=job_b,
            row_number=4,
            record_data={"gene": "CONFLICT"},
            error_reason="Simulated existing rejection",
        )

        session.add(conflict)
        session.commit()

        # Batch 2 stages row 3, then encounters the conflict.
        with pytest.raises(
            ValueError,
            match="Rejected record already exists",
        ):
            commit_ingestion_batch(
                database_session=session,
                job_id=job_b,
                batch_number=2,
                last_record_index=4,
                last_source_line=5,
                accepted_records=[accepted(3)],
                rejected_records=[
                    {
                        "row_number": 4,
                        "source_line": 5,
                        "record_data": {"gene": "INVALID"},
                        "errors": [
                            {
                                "field_path": "gene",
                                "reason_code": "TEST_ERROR",
                                "message": "Invalid gene",
                            }
                        ],
                    }
                ],
            )

        # Batch 2's newly staged row must be rolled back.
        assert count(AcceptedRecord, job_b) == 2
        assert count(JobCheckpoint, job_b) == 1

        checkpoint = get_latest_checkpoint(
            database_session=session,
            job_id=job_b,
        )

        assert checkpoint.batch_number == 1
        assert checkpoint.processed_records == 2

        # Remove only the deliberately injected conflict.
        session.delete(conflict)
        session.commit()

        update_job_status(
            database_session=session,
            job_id=job_b,
            status="failed",
            error_message="Simulated worker interruption",
        )

        retried = prepare_job_retry(
            database_session=session,
            job_id=job_b,
        )

        assert retried.status == "queued"
        assert retried.retry_count == 1
        assert retried.current_batch == 1

        # Commit the previously failed second batch.
        result = commit_ingestion_batch(
            database_session=session,
            job_id=job_b,
            batch_number=2,
            last_record_index=4,
            last_source_line=5,
            accepted_records=[accepted(3), accepted(4)],
            rejected_records=[],
        )

        assert result.replayed is False
        assert result.checkpoint.processed_records == 4
        assert result.checkpoint.accepted_records == 4

        # Verify committed data through a fresh database session.
        session.close()
        session = SessionLocal()

        assert count(AcceptedRecord, job_a) == 2
        assert count(JobCheckpoint, job_a) == 1

        assert count(AcceptedRecord, job_b) == 4
        assert count(JobCheckpoint, job_b) == 2

        saved_a = session.get(IngestionJob, job_a)
        saved_b = session.get(IngestionJob, job_b)

        assert saved_a.status == "completed"
        assert saved_a.retry_count == 0
        assert saved_a.processed_records == 2

        assert saved_b.retry_count == 1
        assert saved_b.processed_records == 4
        assert saved_b.current_batch == 2

    finally:
        session.rollback()

        if dataset_id is not None:
            session.execute(
                delete(Dataset).where(Dataset.id == dataset_id)
            )
            session.commit()

        session.close()
