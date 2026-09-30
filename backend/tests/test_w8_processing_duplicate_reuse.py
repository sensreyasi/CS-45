from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database.connection import SessionLocal
from app.main import app
from app.models.database_models import (
    Dataset,
    FileAsset,
    IngestionJob,
)

client = TestClient(app)

ADMIN_HEADERS = {
    "Authorization": "Bearer admin-local-test-token"
}


@pytest.mark.parametrize(
    (
        "extension",
        "content_type",
        "content",
    ),
    [
        (
            "csv",
            "text/csv",
            (
                b"variant_id,chromosome,position,p_value\n"
                b"rs-processing-csv,1,100,0.01\n"
            ),
        ),
        (
            "json",
            "application/json",
            (
                b'[{"variant_id":"rs-processing-json",'
                b'"chromosome":"1","position":100,'
                b'"p_value":0.01}]'
            ),
        ),
        (
            "ndjson",
            "application/x-ndjson",
            (
                b'{"variant_id":"rs-processing-ndjson",'
                b'"chromosome":"1","position":100,'
                b'"p_value":0.01}\n'
            ),
        ),
    ],
)
def test_same_user_duplicate_reuses_processing_job(
    extension,
    content_type,
    content,
):
    dataset_name = (
        f"w8-processing-duplicate-{uuid4().hex}"
    )
    filename = f"{dataset_name}.{extension}"
    first_job_id = None
    dataset_id = None

    try:
        with patch(
            "app.services.async_upload_service."
            "process_ingestion_job.delay"
        ) as first_queue:
            first_response = client.post(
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

        assert first_response.status_code == 202

        first_data = first_response.json()
        first_job_id = first_data["job_id"]

        assert first_data["status"] == "queued"
        first_queue.assert_called_once_with(
            first_job_id
        )

        with SessionLocal() as database_session:
            first_job = database_session.get(
                IngestionJob,
                first_job_id,
            )

            assert first_job is not None

            first_file = database_session.get(
                FileAsset,
                first_job.file_id,
            )

            assert first_file is not None
            dataset_id = first_file.dataset_id

            first_job.status = "processing"
            database_session.commit()

        with patch(
            "app.services.async_upload_service."
            "process_ingestion_job.delay"
        ) as duplicate_queue:
            duplicate_response = client.post(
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

        assert duplicate_response.status_code == 200

        duplicate_data = duplicate_response.json()

        assert duplicate_data["job_id"] == first_job_id
        assert duplicate_data["status"] == "processing"
        assert "already exists" in (
            duplicate_data["message"].lower()
        )

        duplicate_queue.assert_not_called()

        with SessionLocal() as database_session:
            dataset = database_session.get(
                Dataset,
                dataset_id,
            )

            assert dataset is not None

            files = database_session.scalars(
                select(FileAsset).where(
                    FileAsset.dataset_id
                    == dataset_id
                )
            ).all()

            jobs = database_session.scalars(
                select(IngestionJob)
                .join(
                    FileAsset,
                    IngestionJob.file_id
                    == FileAsset.id,
                )
                .where(
                    FileAsset.dataset_id
                    == dataset_id
                )
            ).all()

            assert len(files) == 1
            assert len(jobs) == 1
            assert str(jobs[0].job_id) == first_job_id
            assert jobs[0].status == "processing"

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
