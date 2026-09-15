from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.database.connection import SessionLocal
from app.models.database_models import (
    AcceptedRecord,
    Dataset,
    IngestionJob,
    RejectedRecord,
)
from app.services.database_service import (
    complete_job,
    create_dataset,
    create_file_asset,
    create_ingestion_job,
    get_ingestion_job,
    save_accepted_records,
    save_rejected_records,
    start_job,
)


def remove_test_dataset(database_session, dataset_id: int) -> None:
    """Remove the test dataset and all dependent records."""

    database_session.rollback()

    database_session.execute(
        delete(Dataset).where(Dataset.id == dataset_id)
    )

    database_session.commit()


def test_complete_database_ingestion_flow():
    """Test dataset, file, job, accepted and rejected storage."""

    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset = create_dataset(
            database_session=database_session,
            name="Test Genetics Dataset",
            description="Automated database service test",
        )
        dataset_id = dataset.id

        sample_content = b"variant_id,position\nrs1001,12345"
        checksum = sha256(sample_content).hexdigest()

        file_asset = create_file_asset(
            database_session=database_session,
            dataset_id=dataset.id,
            original_filename="sample.csv",
            stored_filename="test_sample.csv",
            file_size=len(sample_content),
            checksum_sha256=checksum,
        )

        job_id = str(uuid4())

        ingestion_job = create_ingestion_job(
            database_session=database_session,
            job_id=job_id,
            file_id=file_asset.id,
            status="received",
        )

        assert ingestion_job.job_id == job_id
        assert ingestion_job.status == "received"
        assert ingestion_job.total_records == 0

        running_job = start_job(
            database_session=database_session,
            job_id=job_id,
        )

        assert running_job.status == "running"
        assert running_job.started_at is not None

        accepted_rows = save_accepted_records(
            database_session=database_session,
            job_id=job_id,
            records=[
                {
                    "row_number": 1,
                    "record_data": {
                        "variant_id": "rs1001",
                        "chromosome": "1",
                        "position": 12345,
                        "p_value": 0.05,
                    },
                },
                {
                    "row_number": 2,
                    "record": {
                        "variant_id": "rs1002",
                        "chromosome": "2",
                        "position": 45231,
                        "p_value": 0.001,
                    },
                },
            ],
        )

        rejected_rows = save_rejected_records(
            database_session=database_session,
            job_id=job_id,
            records=[
                {
                    "row_number": 3,
                    "record": {
                        "variant_id": "rs1003",
                        "chromosome": "3",
                        "position": "abc",
                        "p_value": 1.3,
                    },
                    "errors": [
                        "position must be an integer",
                        "p_value must be between 0 and 1",
                    ],
                }
            ],
        )

        assert len(accepted_rows) == 2
        assert len(rejected_rows) == 1

        completed_job = complete_job(
            database_session=database_session,
            job_id=job_id,
            total_records=3,
            accepted_count=2,
            rejected_count=1,
            accepted_output_location=(
                "results/test-job/accepted.ndjson"
            ),
            rejected_output_location=(
                "results/test-job/rejected.ndjson"
            ),
        )

        assert completed_job.status == "completed"
        assert completed_job.total_records == 3
        assert completed_job.accepted_records == 2
        assert completed_job.rejected_records == 1
        assert completed_job.completed_at is not None

        assert (
            completed_job.accepted_output_location
            == "results/test-job/accepted.ndjson"
        )

        assert (
            completed_job.rejected_output_location
            == "results/test-job/rejected.ndjson"
        )

        accepted_count = database_session.scalar(
            select(func.count(AcceptedRecord.id)).where(
                AcceptedRecord.job_id == job_id
            )
        )

        rejected_count = database_session.scalar(
            select(func.count(RejectedRecord.id)).where(
                RejectedRecord.job_id == job_id
            )
        )

        assert accepted_count == 2
        assert rejected_count == 1

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_duplicate_job_rolls_back_transaction():
    """Confirm that a failed insert rolls back the DB session."""

    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset = create_dataset(
            database_session=database_session,
            name="Rollback Test Dataset",
        )
        dataset_id = dataset.id

        sample_content = b"rollback test"
        checksum = sha256(sample_content).hexdigest()

        file_asset = create_file_asset(
            database_session=database_session,
            dataset_id=dataset.id,
            original_filename="rollback.csv",
            stored_filename="rollback_test.csv",
            file_size=len(sample_content),
            checksum_sha256=checksum,
        )

        job_id = str(uuid4())

        original_job = create_ingestion_job(
            database_session=database_session,
            job_id=job_id,
            file_id=file_asset.id,
        )

        database_session.expunge(original_job)

        with pytest.raises(IntegrityError):
            create_ingestion_job(
                database_session=database_session,
                job_id=job_id,
                file_id=file_asset.id,
            )

        saved_job = get_ingestion_job(
            database_session=database_session,
            job_id=job_id,
        )

        assert saved_job is not None
        assert saved_job.job_id == job_id
        assert saved_job.status == "received"

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()



@pytest.mark.parametrize(
    ("status", "expects_started_at"),
    [
        ("queued", False),
        ("processing", True),
        ("completed_with_errors", False),
    ],
)
def test_create_job_supports_week_6_statuses(
    status,
    expects_started_at,
):
    """Confirm asynchronous Week 6 statuses can be persisted."""

    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset = create_dataset(
            database_session=database_session,
            name=f"Week 6 Status Test {uuid4()}",
            description="Asynchronous job-status test",
        )
        dataset_id = dataset.id

        sample_content = (
            f"status-test-{status}-{uuid4()}".encode("utf-8")
        )
        checksum = sha256(sample_content).hexdigest()

        file_asset = create_file_asset(
            database_session=database_session,
            dataset_id=dataset.id,
            original_filename=f"{status}.json",
            stored_filename=(
                f"temporary/{status}-{uuid4()}.json"
            ),
            file_size=len(sample_content),
            checksum_sha256=checksum,
        )

        job_id = str(uuid4())

        ingestion_job = create_ingestion_job(
            database_session=database_session,
            job_id=job_id,
            file_id=file_asset.id,
            status=status,
        )

        assert ingestion_job.job_id == job_id
        assert ingestion_job.status == status

        if expects_started_at:
            assert ingestion_job.started_at is not None
        else:
            assert ingestion_job.started_at is None

        retrieved_job = get_ingestion_job(
            database_session=database_session,
            job_id=job_id,
        )

        assert retrieved_job is not None
        assert retrieved_job.status == status

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()
