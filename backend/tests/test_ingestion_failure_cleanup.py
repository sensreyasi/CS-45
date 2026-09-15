from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

import app.services.ingestion_service as ingestion_service
from app.database.connection import SessionLocal
from app.main import app
from app.models.database_models import (
    AcceptedRecord,
    Dataset,
    DatasetVersion,
    FileAsset,
    IngestionJob,
    JobCheckpoint,
    RejectedRecord,
)


client = TestClient(
    app,
    raise_server_exceptions=False,
)


def test_fatal_failure_removes_partial_output(
    monkeypatch,
):
    unique_name = (
        f"e2e_fatal_{uuid4().hex}"
    )

    filename = f"{unique_name}.csv"

    csv_content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs-ok,1,100,0.05\n"
        b"rs-bad,2,hello,1.2\n"
    )

    def force_fatal_failure(*args, **kwargs):
        raise RuntimeError(
            "forced rejected-record failure"
        )

    monkeypatch.setattr(
        "app.services.ingestion_service."
        "commit_ingestion_batch",
        force_fatal_failure,
    )

    response = client.post(
        "/api/files/upload",
        files={
            "file": (
                filename,
                csv_content,
                "text/csv",
            )
        },
    )

    assert response.status_code == 500

    dataset_id = None

    try:
        with SessionLocal() as database_session:
            dataset = database_session.scalars(
                select(Dataset).where(
                    Dataset.name == unique_name
                )
            ).first()

            assert dataset is not None

            dataset_id = dataset.id

            file_asset = database_session.scalars(
                select(FileAsset).where(
                    FileAsset.dataset_id
                    == dataset.id
                )
            ).one()

            job = database_session.scalars(
                select(IngestionJob).where(
                    IngestionJob.file_id
                    == file_asset.id
                )
            ).one()

            assert job.status == "failed"

            assert (
                "forced rejected-record failure"
                in job.error_message
            )

            accepted_rows = (
                database_session.scalars(
                    select(AcceptedRecord).where(
                        AcceptedRecord.job_id
                        == job.job_id
                    )
                ).all()
            )

            rejected_rows = (
                database_session.scalars(
                    select(RejectedRecord).where(
                        RejectedRecord.job_id
                        == job.job_id
                    )
                ).all()
            )

            assert accepted_rows == []
            assert rejected_rows == []

    finally:
        if dataset_id is not None:
            with SessionLocal() as database_session:
                dataset = database_session.get(
                    Dataset,
                    dataset_id,
                )

                if dataset is not None:
                    database_session.delete(dataset)
                    database_session.commit()


def test_same_file_can_retry_after_fatal_failure(
    monkeypatch,
):
    unique_name = (
        f"e2e_retry_{uuid4().hex}"
    )

    filename = f"{unique_name}.csv"

    csv_content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs-retry,1,100,0.05\n"
    )

    def force_fatal_failure(*args, **kwargs):
        raise RuntimeError(
            "forced first-attempt failure"
        )

    monkeypatch.setattr(
        "app.services.ingestion_service."
        "commit_ingestion_batch",
        force_fatal_failure,
    )

    first_response = client.post(
        "/api/files/upload",
        files={
            "file": (
                filename,
                csv_content,
                "text/csv",
            )
        },
    )

    assert first_response.status_code == 500

    failed_job_id = None

    try:
        with SessionLocal() as database_session:
            first_dataset = database_session.scalars(
                select(Dataset).where(
                    Dataset.name == unique_name
                )
            ).one()

            first_file = database_session.scalars(
                select(FileAsset).where(
                    FileAsset.dataset_id
                    == first_dataset.id
                )
            ).one()

            failed_job = database_session.scalars(
                select(IngestionJob).where(
                    IngestionJob.file_id
                    == first_file.id
                )
            ).one()

            failed_job_id = str(
                failed_job.job_id
            )

            assert failed_job.status == "failed"

            failed_accepted = (
                database_session.scalars(
                    select(AcceptedRecord).where(
                        AcceptedRecord.job_id
                        == failed_job.job_id
                    )
                ).all()
            )

            failed_rejected = (
                database_session.scalars(
                    select(RejectedRecord).where(
                        RejectedRecord.job_id
                        == failed_job.job_id
                    )
                ).all()
            )

            assert failed_accepted == []
            assert failed_rejected == []

        # Restore the real atomic batch writer
        # before retrying the same upload.
        monkeypatch.undo()

        second_response = client.post(
            "/api/files/upload",
            files={
                "file": (
                    filename,
                    csv_content,
                    "text/csv",
                )
            },
        )

        assert second_response.status_code == 200

        second_data = second_response.json()

        completed_job_id = second_data[
            "job_id"
        ]

        assert completed_job_id != failed_job_id
        assert second_data["status"] == "completed"
        assert second_data["total_records"] == 1
        assert second_data["accepted_records"] == 1
        assert second_data["rejected_records"] == 0

        with SessionLocal() as database_session:
            datasets = database_session.scalars(
                select(Dataset).where(
                    Dataset.name == unique_name
                )
            ).all()

            # A retry remains under the same logical dataset.
            assert len(datasets) == 1

            dataset = datasets[0]

            versions = database_session.scalars(
                select(DatasetVersion)
                .where(
                    DatasetVersion.dataset_id
                    == dataset.id
                )
                .order_by(
                    DatasetVersion.version_number.asc()
                )
            ).all()

            # Both attempts have identical content, so they
            # refer to the same persisted dataset version.
            assert len(versions) == 1
            assert versions[0].version_number == 1

            file_assets = database_session.scalars(
                select(FileAsset).where(
                    FileAsset.dataset_id == dataset.id
                )
            ).all()

            assert len(file_assets) == 2

            assert all(
                file_asset.dataset_version_id
                == versions[0].id
                for file_asset in file_assets
            )

            jobs = database_session.scalars(
                select(IngestionJob).where(
                    IngestionJob.file_id.in_(
                        [
                            file_asset.id
                            for file_asset
                            in file_assets
                        ]
                    )
                )
            ).all()

            assert len(jobs) == 2

            statuses = sorted(
                job.status
                for job in jobs
            )

            assert statuses == [
                "completed",
                "failed",
            ]

            completed_job = next(
                job
                for job in jobs
                if job.status == "completed"
            )

            completed_rows = (
                database_session.scalars(
                    select(AcceptedRecord).where(
                        AcceptedRecord.job_id
                        == completed_job.job_id
                    )
                ).all()
            )

            assert len(completed_rows) == 1

            assert (
                completed_rows[0]
                .record_data["variant_id"]
                == "rs-retry"
            )

    finally:
        with SessionLocal() as database_session:
            datasets = database_session.scalars(
                select(Dataset).where(
                    Dataset.name == unique_name
                )
            ).all()

            for dataset in datasets:
                database_session.delete(dataset)

            database_session.commit()


def test_failure_after_first_batch_preserves_committed_batch(
    monkeypatch,
):
    unique_name = (
        f"e2e_partial_batch_{uuid4().hex}"
    )

    filename = f"{unique_name}.csv"

    csv_content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs-first,1,100,0.05\n"
        b"rs-second,2,200,0.10\n"
    )

    real_commit_ingestion_batch = (
        ingestion_service.commit_ingestion_batch
    )

    def fail_second_batch(*args, **kwargs):
        batch_number = kwargs.get("batch_number")

        if batch_number is None and len(args) >= 3:
            batch_number = args[2]

        if batch_number == 2:
            raise RuntimeError(
                "forced second-batch failure"
            )

        return real_commit_ingestion_batch(
            *args,
            **kwargs,
        )

    # Force each input record into a separate batch.
    monkeypatch.setattr(
        ingestion_service,
        "DEFAULT_BATCH_SIZE",
        1,
    )

    monkeypatch.setattr(
        ingestion_service,
        "commit_ingestion_batch",
        fail_second_batch,
    )

    response = client.post(
        "/api/files/upload",
        files={
            "file": (
                filename,
                csv_content,
                "text/csv",
            )
        },
    )

    assert response.status_code == 500

    try:
        with SessionLocal() as database_session:
            dataset = database_session.scalars(
                select(Dataset).where(
                    Dataset.name == unique_name
                )
            ).one()

            file_asset = database_session.scalars(
                select(FileAsset).where(
                    FileAsset.dataset_id
                    == dataset.id
                )
            ).one()

            job = database_session.scalars(
                select(IngestionJob).where(
                    IngestionJob.file_id
                    == file_asset.id
                )
            ).one()

            assert job.status == "failed"

            assert (
                job.error_message
                == "forced second-batch failure"
            )

            accepted_rows = database_session.scalars(
                select(AcceptedRecord)
                .where(
                    AcceptedRecord.job_id
                    == job.job_id
                )
                .order_by(
                    AcceptedRecord.row_number.asc()
                )
            ).all()

            rejected_rows = database_session.scalars(
                select(RejectedRecord).where(
                    RejectedRecord.job_id
                    == job.job_id
                )
            ).all()

            checkpoints = database_session.scalars(
                select(JobCheckpoint).where(
                    JobCheckpoint.job_id
                    == job.job_id
                )
            ).all()

            # Batch 1 was committed before batch 2 failed.
            # Its row and checkpoint must remain together.
            assert len(accepted_rows) == 1
            assert accepted_rows[0].row_number == 1
            assert (
                accepted_rows[0]
                .record_data["variant_id"]
                == "rs-first"
            )

            assert rejected_rows == []

            assert len(checkpoints) == 1

            checkpoint = checkpoints[0]

            assert checkpoint.batch_number == 1
            assert checkpoint.last_record_index == 1
            assert checkpoint.last_source_line == 2
            assert checkpoint.processed_records == 1
            assert checkpoint.accepted_records == 1
            assert checkpoint.rejected_records == 0
            assert checkpoint.error_count == 0

    finally:
        with SessionLocal() as database_session:
            datasets = database_session.scalars(
                select(Dataset).where(
                    Dataset.name == unique_name
                )
            ).all()

            for dataset in datasets:
                database_session.delete(dataset)

            database_session.commit()
