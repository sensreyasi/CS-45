from uuid import uuid4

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
        "save_rejected_records",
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
