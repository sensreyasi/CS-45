from hashlib import sha256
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
    ValidationError,
)
from app.tasks.ingestion_tasks import (
    process_ingestion_job,
)

client = TestClient(app)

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
    assert "message" in response_data

    queue_task.assert_called_once_with(job_id)

    process_ingestion_job.run(job_id)

    return job_id

def cleanup_job(job_id: str) -> None:
    """
    Delete the dataset belonging to a test ingestion.

    Database cascade removes the related file, job,
    accepted records and rejected records.
    """

    with SessionLocal() as database_session:
        job = database_session.get(
            IngestionJob,
            job_id,
        )

        if job is None:
            return

        file_asset = database_session.get(
            FileAsset,
            job.file_id,
        )

        if file_asset is None:
            return

        dataset = database_session.get(
            Dataset,
            file_asset.dataset_id,
        )

        if dataset is not None:
            database_session.delete(dataset)
            database_session.commit()


def test_json_upload_preserves_native_values_in_postgres():
    json_content = b"""[
        {
            "variant_id": "rs-json-1001",
            "chromosome": "1",
            "position": 12345,
            "p_value": 0.05,
            "active": true,
            "note": null
        }
    ]"""

    job_id = None

    try:
        job_id = upload_and_run_worker(
            filename="e2e_native.json",
            content=json_content,
            content_type="application/json",
        )

        with SessionLocal() as database_session:
            job = database_session.get(
                IngestionJob,
                job_id,
            )

            assert job is not None
            assert job.status == "completed"
            assert job.total_records == 1
            assert job.accepted_records == 1
            assert job.rejected_records == 0

            file_asset = database_session.get(
                FileAsset,
                job.file_id,
            )

            assert file_asset is not None
            assert (
                file_asset.original_filename
                == "e2e_native.json"
            )
            assert file_asset.file_size == len(
                json_content
            )
            assert file_asset.checksum_sha256 == (
                sha256(json_content).hexdigest()
            )

            accepted_rows = database_session.scalars(
                select(AcceptedRecord).where(
                    AcceptedRecord.job_id == job_id
                )
            ).all()

            rejected_rows = database_session.scalars(
                select(RejectedRecord).where(
                    RejectedRecord.job_id == job_id
                )
            ).all()

            assert len(accepted_rows) == 1
            assert len(rejected_rows) == 0

            record = accepted_rows[0].record_data

            assert record["variant_id"] == "rs-json-1001"
            assert record["position"] == 12345
            assert isinstance(
                record["position"],
                int,
            )
            assert record["p_value"] == 0.05
            assert isinstance(
                record["p_value"],
                float,
            )
            assert record["active"] is True
            assert record["note"] is None
            assert accepted_rows[0].row_number == 1

    finally:
        cleanup_job(job_id)


def test_ndjson_upload_persists_accepted_and_rejected_records():
    ndjson_content = (
        b'{"variant_id":"rs-ndjson-1",'
        b'"chromosome":"1",'
        b'"position":100,'
        b'"p_value":0.01,'
        b'"active":false}\n'
        b'\n'
        b'{"variant_id":"rs-ndjson-2",'
        b'"chromosome":"2",'
        b'"position":"hello",'
        b'"p_value":1.2,'
        b'"note":null}\n'
    )

    job_id = None

    try:
        job_id = upload_and_run_worker(
            filename="e2e_records.ndjson",
            content=ndjson_content,
            content_type="application/x-ndjson",
        )

        with SessionLocal() as database_session:
            job = database_session.get(
                IngestionJob,
                job_id,
            )

            assert job is not None
            assert job.status == "completed_with_errors"
            assert job.total_records == 2
            assert job.accepted_records == 1
            assert job.rejected_records == 1

            accepted_rows = database_session.scalars(
                select(AcceptedRecord).where(
                    AcceptedRecord.job_id == job_id
                )
            ).all()

            rejected_rows = database_session.scalars(
                select(RejectedRecord).where(
                    RejectedRecord.job_id == job_id
                )
            ).all()

            assert len(accepted_rows) == 1
            assert len(rejected_rows) == 1

            accepted = accepted_rows[0]

            assert accepted.row_number == 1
            assert (
                accepted.record_data["variant_id"]
                == "rs-ndjson-1"
            )
            assert accepted.record_data["position"] == 100
            assert isinstance(
                accepted.record_data["position"],
                int,
            )
            assert accepted.record_data["active"] is False

            rejected = rejected_rows[0]

            assert rejected.row_number == 2
            assert rejected.source_line == 3
            assert (
                rejected.record_data["variant_id"]
                == "rs-ndjson-2"
            )
            assert rejected.record_data["p_value"] == 1.2
            assert isinstance(
                rejected.record_data["p_value"],
                float,
            )
            assert rejected.record_data["note"] is None

            assert set(
                rejected.error_reason.split("; ")
            ) == {
                "Value must be of type integer",
                "Value must be less than or equal to 1",
            }

            checkpoints = database_session.scalars(
                select(JobCheckpoint).where(
                    JobCheckpoint.job_id == job_id
                )
            ).all()

            assert len(checkpoints) == 1

            checkpoint = checkpoints[0]

            assert checkpoint.batch_number == 1
            assert checkpoint.last_record_index == 2
            assert checkpoint.last_source_line == 3
            assert checkpoint.processed_records == 2
            assert checkpoint.accepted_records == 1
            assert checkpoint.rejected_records == 1
            assert checkpoint.error_count == 2

            validation_errors = database_session.scalars(
                select(ValidationError)
                .where(
                    ValidationError.job_id == job_id
                )
                .order_by(
                    ValidationError.id.asc()
                )
            ).all()

            assert len(validation_errors) == 2

            assert {
                error.message
                for error in validation_errors
            } == {
                "Value must be of type integer",
                "Value must be less than or equal to 1",
            }

    finally:
        cleanup_job(job_id)


def test_ndjson_octet_stream_completes_existing_async_workflow():
    ndjson_content = (
        b'{"variant_id":"rs-octet-1",'
        b'"chromosome":"1",'
        b'"position":100,'
        b'"p_value":0.01}\n'
    )

    filename = (
        f"e2e_octet_{uuid4().hex}.ndjson"
    )
    job_id = None

    try:
        job_id = upload_and_run_worker(
            filename=filename,
            content=ndjson_content,
            content_type="application/octet-stream",
        )

        with SessionLocal() as database_session:
            job = database_session.get(
                IngestionJob,
                job_id,
            )

            assert job is not None
            assert job.status == "completed"
            assert job.total_records == 1
            assert job.accepted_records == 1
            assert job.rejected_records == 0

            file_asset = database_session.get(
                FileAsset,
                job.file_id,
            )

            assert file_asset is not None
            assert file_asset.source_format == "ndjson"
            assert file_asset.parser_version == "ndjson-v1"

            accepted_rows = database_session.scalars(
                select(AcceptedRecord).where(
                    AcceptedRecord.job_id == job_id
                )
            ).all()

            rejected_rows = database_session.scalars(
                select(RejectedRecord).where(
                    RejectedRecord.job_id == job_id
                )
            ).all()

            assert len(accepted_rows) == 1
            assert len(rejected_rows) == 0
            assert (
                accepted_rows[0]
                .record_data["variant_id"]
                == "rs-octet-1"
            )

    finally:
        cleanup_job(job_id)


def test_completed_duplicate_upload_reuses_existing_job():
    json_content = b"""[
        {
            "variant_id": "rs-duplicate-1001",
            "chromosome": "1",
            "position": 12345,
            "p_value": 0.05,
            "active": true,
            "note": null
        }
    ]"""

    unique_name = (
        f"e2e_duplicate_{uuid4().hex}"
    )

    filename = f"{unique_name}.json"
    first_job_id = None

    try:
        first_job_id = upload_and_run_worker(
            filename=filename,
            content=json_content,
            content_type="application/json",
        )

        with patch(
            "app.services.async_upload_service."
            "process_ingestion_job.delay"
        ) as queue_task:
            second_response = client.post(
                "/api/files/upload",
                headers=ADMIN_HEADERS,
                files={
                    "file": (
                        filename,
                        json_content,
                        "application/json",
                    )
                },
            )

        assert second_response.status_code == 200

        second_data = second_response.json()

        assert second_data["job_id"] == first_job_id
        assert second_data["status"] == "completed"
        assert "message" in second_data

        # A completed duplicate must not create or queue
        # another ingestion job.
        queue_task.assert_not_called()

        with SessionLocal() as database_session:
            datasets = database_session.scalars(
                select(Dataset).where(
                    Dataset.name == unique_name
                )
            ).all()

            assert len(datasets) == 1

            file_assets = database_session.scalars(
                select(FileAsset).where(
                    FileAsset.dataset_id
                    == datasets[0].id
                )
            ).all()

            assert len(file_assets) == 1

            jobs = database_session.scalars(
                select(IngestionJob).where(
                    IngestionJob.file_id
                    == file_assets[0].id
                )
            ).all()

            assert len(jobs) == 1
            assert str(jobs[0].job_id) == first_job_id
            assert jobs[0].status == "completed"

            accepted_rows = database_session.scalars(
                select(AcceptedRecord).where(
                    AcceptedRecord.job_id == first_job_id
                )
            ).all()

            assert len(accepted_rows) == 1

    finally:
        cleanup_job(first_job_id)


def test_changed_file_content_creates_new_dataset_version():
    first_content = b"""[
        {
            "variant_id": "rs-version-1001",
            "chromosome": "1",
            "position": 100,
            "p_value": 0.01
        }
    ]"""

    second_content = b"""[
        {
            "variant_id": "rs-version-1002",
            "chromosome": "1",
            "position": 200,
            "p_value": 0.02
        }
    ]"""

    unique_name = (
        f"e2e_versioned_{uuid4().hex}"
    )

    filename = f"{unique_name}.json"
    first_job_id = None
    second_job_id = None

    try:
        first_job_id = upload_and_run_worker(
            filename=filename,
            content=first_content,
            content_type="application/json",
        )

        second_job_id = upload_and_run_worker(
            filename=filename,
            content=second_content,
            content_type="application/json",
        )

        assert second_job_id != first_job_id

        with SessionLocal() as database_session:
            datasets = database_session.scalars(
                select(Dataset).where(
                    Dataset.name == unique_name
                )
            ).all()

            # There must be one logical dataset.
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

            assert [
                version.version_number
                for version in versions
            ] == [1, 2]

            assert {
                version.checksum_sha256
                for version in versions
            } == {
                sha256(first_content).hexdigest(),
                sha256(second_content).hexdigest(),
            }

            file_assets = database_session.scalars(
                select(FileAsset).where(
                    FileAsset.dataset_id
                    == dataset.id
                )
            ).all()

            assert len(file_assets) == 2

            assert {
                file_asset.dataset_version_id
                for file_asset in file_assets
            } == {
                version.id
                for version in versions
            }

            assert all(
                file_asset.dataset_version_id
                is not None
                for file_asset in file_assets
            )

            assert all(
                file_asset.source_format == "json"
                for file_asset in file_assets
            )

            assert all(
                file_asset.parser_version == "json-v1"
                for file_asset in file_assets
            )

            checksums = {
                file_asset.checksum_sha256
                for file_asset in file_assets
            }

            assert checksums == {
                sha256(first_content).hexdigest(),
                sha256(second_content).hexdigest(),
            }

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

            assert {
                str(job.job_id)
                for job in jobs
            } == {
                first_job_id,
                second_job_id,
            }

            assert all(
                job.status == "completed"
                for job in jobs
            )

    finally:
        cleanup_job(first_job_id)

        if second_job_id != first_job_id:
            cleanup_job(second_job_id)
