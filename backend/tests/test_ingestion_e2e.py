from hashlib import sha256
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database.connection import SessionLocal
from app.main import app
from app.models.database_models import (
    AcceptedRecord,
    Dataset,
    FileAsset,
    IngestionJob,
    RejectedRecord,
)


client = TestClient(app)


@pytest.mark.parametrize(
    (
        "filename",
        "content",
        "content_type",
        "expected_format",
    ),
    [
        (
            "e2e_ingestion.csv",
            (
                b"variant_id,chromosome,position,p_value\n"
                b"rs1001,1,12345,0.05\n"
            ),
            "text/csv",
            "csv",
        ),
        (
            "e2e_ingestion.json",
            (
                b'[{"variant_id":"rs1001",'
                b'"chromosome":"1",'
                b'"position":12345,'
                b'"p_value":0.05}]'
            ),
            "application/json",
            "json",
        ),
        (
            "e2e_ingestion.ndjson",
            (
                b'{"variant_id":"rs1001",'
                b'"chromosome":"1",'
                b'"position":12345,'
                b'"p_value":0.05}\n'
            ),
            "application/x-ndjson",
            "ndjson",
        ),
    ],
)
def test_upload_persists_multiformat_queued_ingestion(
    filename,
    content,
    content_type,
    expected_format,
):
    job_id = None

    with patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay"
    ) as queue_task:
        response = client.post(
            "/api/files/upload",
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

    assert response_data["status"] == "queued"
    assert response_data["message"] == "Ingestion queued"

    job_id = response_data["job_id"]

    queue_task.assert_called_once_with(
        job_id
    )

    try:
        with SessionLocal() as database_session:
            job = database_session.get(
                IngestionJob,
                job_id,
            )

            assert job is not None
            assert job.status == "queued"

            file_asset = database_session.get(
                FileAsset,
                job.file_id,
            )

            assert file_asset is not None

            assert (
                file_asset.original_filename
                == filename
            )

            assert (
                file_asset.file_size
                == len(content)
            )

            expected_checksum = sha256(
                content
            ).hexdigest()

            assert (
                file_asset.checksum_sha256
                == expected_checksum
            )

            assert (
                file_asset.source_format
                == expected_format
            )

            assert (
                file_asset.parser_version
                == f"{expected_format}-v1"
            )

            assert (
                file_asset.dataset_version
                is not None
            )

            assert (
                file_asset.dataset_version.version_number
                == 1
            )

            assert (
                file_asset.dataset_version.checksum_sha256
                == expected_checksum
            )

            dataset = database_session.get(
                Dataset,
                file_asset.dataset_id,
            )

            assert dataset is not None

            assert (
                dataset.name
                == "e2e_ingestion"
            )

            accepted_rows = (
                database_session.scalars(
                    select(
                        AcceptedRecord
                    ).where(
                        AcceptedRecord.job_id
                        == job_id
                    )
                ).all()
            )

            rejected_rows = (
                database_session.scalars(
                    select(
                        RejectedRecord
                    ).where(
                        RejectedRecord.job_id
                        == job_id
                    )
                ).all()
            )

            assert accepted_rows == []
            assert rejected_rows == []

    finally:
        if job_id is not None:
            with SessionLocal() as database_session:
                job = database_session.get(
                    IngestionJob,
                    job_id,
                )

                if job is not None:
                    file_asset = database_session.get(
                        FileAsset,
                        job.file_id,
                    )

                    if file_asset is not None:
                        dataset = database_session.get(
                            Dataset,
                            file_asset.dataset_id,
                        )

                        if dataset is not None:
                            database_session.delete(
                                dataset
                            )

                            database_session.commit()