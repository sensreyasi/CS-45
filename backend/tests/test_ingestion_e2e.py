from hashlib import sha256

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

ADMIN_HEADERS = {
    "Authorization": "Bearer admin-local-test-token"
}


def test_upload_persists_complete_ingestion():
    csv_content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs1001,1,12345,0.05\n"
        b"rs1002,2,hello,1.2\n"
    )

    response = client.post(
        "/api/files/upload",
        files={
            "file": (
                "e2e_ingestion.csv",
                csv_content,
                "text/csv",
            )
        },
        headers=ADMIN_HEADERS,
    )

    assert response.status_code == 200

    response_data = response.json()
    job_id = response_data["job_id"]

    try:
        with SessionLocal() as database_session:
            job = database_session.get(
                IngestionJob,
                job_id,
            )

            assert job is not None
            assert job.status == "completed"
            assert job.total_records == 2
            assert job.accepted_records == 1
            assert job.rejected_records == 1

            file_asset = database_session.get(
                FileAsset,
                job.file_id,
            )

            assert file_asset is not None
            assert (
                file_asset.original_filename
                == "e2e_ingestion.csv"
            )
            assert file_asset.file_size == len(csv_content)
            assert file_asset.checksum_sha256 == sha256(
                csv_content
            ).hexdigest()

            dataset = database_session.get(
                Dataset,
                file_asset.dataset_id,
            )

            assert dataset is not None
            assert dataset.name == "e2e_ingestion"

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

            assert (
                accepted_rows[0].record_data["variant_id"]
                == "rs1001"
            )
            assert (
                rejected_rows[0].record_data["variant_id"]
                == "rs1002"
            )
            assert (
                rejected_rows[0].error_reason
                == (
                    "position must be integer; "
                    "p_value must be between 0 and 1"
                )
            )

    finally:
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
                        database_session.delete(dataset)
                        database_session.commit()