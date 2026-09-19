from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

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
from app.services.batch_persistence_service import (
    commit_ingestion_batch as real_commit_ingestion_batch,
)
from app.tasks.ingestion_tasks import (
    process_ingestion_job,
)


client = TestClient(
    app,
    raise_server_exceptions=False,
)

ADMIN_HEADERS = {
    "Authorization": "Bearer admin-local-test-token"
}


def upload_and_run_worker(
    *,
    filename,
    content,
    content_type,
):
    with patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay"
    ) as queue_task:
        response = client.post(
            "/api/files/upload",
            headers=ADMIN_HEADERS,
            files={
                "file": (
                    filename,
                    content,
                    content_type,
                )
            },
        )

    assert response.status_code == 202

    response_data = response.json()
    job_id = response_data["job_id"]

    assert response_data["status"] == "queued"

    queue_task.assert_called_once_with(job_id)

    worker_result = process_ingestion_job.run(
        job_id
    )

    return job_id, worker_result


def cleanup_dataset(dataset_name):
    with SessionLocal() as database_session:
        datasets = database_session.scalars(
            select(Dataset).where(
                Dataset.name == dataset_name
            )
        ).all()

        for dataset in datasets:
            database_session.delete(dataset)

        database_session.commit()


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
        "app.tasks.ingestion_tasks."
        "commit_ingestion_batch",
        force_fatal_failure,
    )

    job_id = None

    try:
        job_id, worker_result = (
            upload_and_run_worker(
                filename=filename,
                content=csv_content,
                content_type="text/csv",
            )
        )

        assert worker_result["status"] == "failed"
        assert (
            worker_result["message"]
            == "Worker processing failed"
        )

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

            assert str(job.job_id) == job_id
            assert job.status == "failed"
            assert (
                job.error_message
                == "Worker processing failed"
            )

            accepted_rows = database_session.scalars(
                select(AcceptedRecord).where(
                    AcceptedRecord.job_id
                    == job.job_id
                )
            ).all()

            rejected_rows = database_session.scalars(
                select(RejectedRecord).where(
                    RejectedRecord.job_id
                    == job.job_id
                )
            ).all()

            assert accepted_rows == []
            assert rejected_rows == []

    finally:
        cleanup_dataset(unique_name)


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
        "app.tasks.ingestion_tasks."
        "commit_ingestion_batch",
        force_fatal_failure,
    )

    failed_job_id = None

    try:
        failed_job_id, first_result = (
            upload_and_run_worker(
                filename=filename,
                content=csv_content,
                content_type="text/csv",
            )
        )

        assert first_result["status"] == "failed"

        with SessionLocal() as database_session:
            failed_job = database_session.get(
                IngestionJob,
                failed_job_id,
            )

            assert failed_job is not None
            assert failed_job.status == "failed"

            failed_accepted = database_session.scalars(
                select(AcceptedRecord).where(
                    AcceptedRecord.job_id
                    == failed_job_id
                )
            ).all()

            failed_rejected = database_session.scalars(
                select(RejectedRecord).where(
                    RejectedRecord.job_id
                    == failed_job_id
                )
            ).all()

            assert failed_accepted == []
            assert failed_rejected == []

        # Restore the real worker batch writer.
        monkeypatch.undo()

        completed_job_id, second_result = (
            upload_and_run_worker(
                filename=filename,
                content=csv_content,
                content_type="text/csv",
            )
        )

        assert completed_job_id != failed_job_id
        assert second_result["status"] == "completed"
        assert (
            second_result["processed_records"]
            == 1
        )
        assert (
            second_result["accepted_records"]
            == 1
        )
        assert (
            second_result["rejected_records"]
            == 0
        )

        with SessionLocal() as database_session:
            datasets = database_session.scalars(
                select(Dataset).where(
                    Dataset.name == unique_name
                )
            ).all()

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
                            for file_asset in file_assets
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

            completed_rows = database_session.scalars(
                select(AcceptedRecord).where(
                    AcceptedRecord.job_id
                    == completed_job.job_id
                )
            ).all()

            assert len(completed_rows) == 1
            assert (
                completed_rows[0]
                .record_data["variant_id"]
                == "rs-retry"
            )

    finally:
        cleanup_dataset(unique_name)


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

    def fail_second_batch(*args, **kwargs):
        batch_number = kwargs.get(
            "batch_number"
        )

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

    monkeypatch.setattr(
        "app.tasks.ingestion_tasks.BATCH_SIZE",
        1,
    )

    monkeypatch.setattr(
        "app.tasks.ingestion_tasks."
        "commit_ingestion_batch",
        fail_second_batch,
    )

    job_id = None

    try:
        job_id, worker_result = (
            upload_and_run_worker(
                filename=filename,
                content=csv_content,
                content_type="text/csv",
            )
        )

        assert worker_result["status"] == "failed"
        assert (
            worker_result["message"]
            == "Worker processing failed"
        )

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
                == "Worker processing failed"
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

            # Batch 1 remains committed after batch 2 fails.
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
        cleanup_dataset(unique_name)
