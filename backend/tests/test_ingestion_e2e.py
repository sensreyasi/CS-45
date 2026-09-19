import json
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
    FileAsset,
    IngestionJob,
    RejectedRecord,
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
    data=None,
):
    request_kwargs = {
        "headers": ADMIN_HEADERS,
        "files": {
            "file": (
                filename,
                content,
                content_type,
            )
        }
    }

    if data is not None:
        request_kwargs["data"] = data

    with patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay"
    ) as queue_task:
        response = client.post(
            "/api/files/upload",
            **request_kwargs,
        )

    assert response.status_code == 202, response.text

    response_data = response.json()
    job_id = response_data["job_id"]

    assert response_data["status"] == "queued"
    assert "message" in response_data

    queue_task.assert_called_once_with(job_id)

    # Execute the worker directly so this test does not
    # require a running Redis instance.
    process_ingestion_job.run(job_id)

    return job_id


def cleanup_ingestion_job(job_id):
    if job_id is None:
        return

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

        if file_asset is not None:
            dataset = database_session.get(
                Dataset,
                file_asset.dataset_id,
            )

            if dataset is not None:
                database_session.delete(dataset)

        database_session.commit()


def test_upload_persists_complete_ingestion():
    csv_content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs1001,1,12345,0.05\n"
        b"rs1002,2,hello,1.2\n"
    )

    unique_name = (
        f"e2e_ingestion_{uuid4().hex}"
    )

    filename = f"{unique_name}.csv"
    job_id = None

    try:
        job_id = upload_and_run_worker(
            filename=filename,
            content=csv_content,
            content_type="text/csv",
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
                == len(csv_content)
            )
            assert (
                file_asset.checksum_sha256
                == sha256(
                    csv_content
                ).hexdigest()
            )

            dataset = database_session.get(
                Dataset,
                file_asset.dataset_id,
            )

            assert dataset is not None
            assert dataset.name == unique_name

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

            accepted_record = (
                accepted_rows[0].record_data
            )

            assert (
                accepted_record["variant_id"]
                == "rs1001"
            )
            assert accepted_record["position"] == 12345
            assert isinstance(
                accepted_record["position"],
                int,
            )
            assert accepted_record["p_value"] == 0.05
            assert isinstance(
                accepted_record["p_value"],
                float,
            )

            rejected_record = (
                rejected_rows[0].record_data
            )

            assert (
                rejected_record["variant_id"]
                == "rs1002"
            )
            assert rejected_record["position"] == "hello"
            assert rejected_record["p_value"] == "1.2"

            assert set(
                rejected_rows[0].error_reason.split("; ")
            ) == {
                "Value must be of type integer",
                "Value must be less than or equal to 1",
            }

            validation_errors = (
                rejected_rows[0].validation_errors
            )

            assert len(validation_errors) == 2

            errors_by_field = {
                error.field_path: error
                for error in validation_errors
            }

            assert (
                errors_by_field["position"].reason_code
                == "INVALID_TYPE"
            )
            assert (
                errors_by_field["position"].message
                == "Value must be of type integer"
            )
            assert (
                errors_by_field["p_value"].reason_code
                == "MAXIMUM_VALUE"
            )
            assert (
                errors_by_field["p_value"].message
                == (
                    "Value must be less than "
                    "or equal to 1"
                )
            )

    finally:
        cleanup_ingestion_job(job_id)


def test_json_upload_persists_complete_ingestion():
    json_content = (
        b"["
        b'{"variant_id":"rs2001",'
        b'"chromosome":"1",'
        b'"position":"12345",'
        b'"p_value":"0.05"},'
        b'{"variant_id":"rs2002",'
        b'"chromosome":"2",'
        b'"position":"hello",'
        b'"p_value":"1.2"}'
        b"]"
    )

    filename = (
        f"e2e_ingestion_{uuid4().hex}.json"
    )
    job_id = None

    try:
        job_id = upload_and_run_worker(
            filename=filename,
            content=json_content,
            content_type="application/json",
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

            accepted_record = (
                accepted_rows[0].record_data
            )

            assert (
                accepted_record["variant_id"]
                == "rs2001"
            )
            assert accepted_record["position"] == 12345
            assert isinstance(
                accepted_record["position"],
                int,
            )
            assert accepted_record["p_value"] == 0.05
            assert isinstance(
                accepted_record["p_value"],
                float,
            )

            rejected_record = (
                rejected_rows[0].record_data
            )

            assert (
                rejected_record["variant_id"]
                == "rs2002"
            )

            validation_errors = (
                rejected_rows[0].validation_errors
            )

            assert len(validation_errors) == 2

            errors_by_field = {
                error.field_path: error.reason_code
                for error in validation_errors
            }

            assert (
                errors_by_field["position"]
                == "INVALID_TYPE"
            )
            assert (
                errors_by_field["p_value"]
                == "MAXIMUM_VALUE"
            )

    finally:
        cleanup_ingestion_job(job_id)


def test_ndjson_upload_persists_complete_ingestion():
    ndjson_content = (
        b'{"variant_id":"rs3001",'
        b'"chromosome":"1",'
        b'"position":"12345",'
        b'"p_value":"0.05"}\n'
        b'{"variant_id":"rs3002",'
        b'"chromosome":"2",'
        b'"position":"hello",'
        b'"p_value":"0.2"}\n'
    )

    filename = (
        f"e2e_ingestion_{uuid4().hex}.ndjson"
    )
    job_id = None

    try:
        job_id = upload_and_run_worker(
            filename=filename,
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

            accepted_record = (
                accepted_rows[0].record_data
            )

            assert (
                accepted_record["variant_id"]
                == "rs3001"
            )
            assert accepted_record["position"] == 12345
            assert isinstance(
                accepted_record["position"],
                int,
            )
            assert accepted_record["p_value"] == 0.05
            assert isinstance(
                accepted_record["p_value"],
                float,
            )

            rejected_record = (
                rejected_rows[0].record_data
            )

            assert (
                rejected_record["variant_id"]
                == "rs3002"
            )
            assert rejected_rows[0].source_line == 2

            validation_errors = (
                rejected_rows[0].validation_errors
            )

            assert len(validation_errors) == 1
            assert (
                validation_errors[0].field_path
                == "position"
            )
            assert (
                validation_errors[0].reason_code
                == "INVALID_TYPE"
            )
            assert (
                validation_errors[0].message
                == "Value must be of type integer"
            )

    finally:
        cleanup_ingestion_job(job_id)


def test_malformed_ndjson_line_is_persisted_as_rejection():
    ndjson_content = (
        b'{"variant_id":"rs4001",'
        b'"chromosome":"1",'
        b'"position":"12345",'
        b'"p_value":"0.05"}\n'
        b"not-valid-json\n"
    )

    filename = (
        f"e2e_malformed_{uuid4().hex}.ndjson"
    )
    job_id = None

    try:
        job_id = upload_and_run_worker(
            filename=filename,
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

            rejected_rows = database_session.scalars(
                select(RejectedRecord).where(
                    RejectedRecord.job_id == job_id
                )
            ).all()

            assert len(rejected_rows) == 1

            rejected_row = rejected_rows[0]

            assert rejected_row.row_number == 2
            assert rejected_row.source_line == 2

            validation_errors = (
                rejected_row.validation_errors
            )

            assert len(validation_errors) == 1
            assert (
                validation_errors[0].reason_code
                == "PARSE_ERROR"
            )

    finally:
        cleanup_ingestion_job(job_id)


def test_custom_validation_config_is_applied_and_stored():
    unique_name = (
        f"custom_validation_{uuid4().hex}"
    )

    json_content = b"""[
        {
            "gene_id": "  GENE-001  ",
            "score": "2.5"
        }
    ]"""

    validation_config = {
        "required_columns": [
            "gene_id",
            "score",
        ],
        "rules": {
            "gene_id": {
                "required": True,
                "type": "string",
            },
            "score": {
                "required": True,
                "type": "float",
                "minimum": 0,
            },
        },
        "transformations": {
            "trim_whitespace": True,
            "blank_to_null": True,
            "cast_types": True,
        },
        "config_version": "gene-validation-v1",
    }

    job_id = None

    try:
        job_id = upload_and_run_worker(
            filename=f"{unique_name}.json",
            content=json_content,
            content_type="application/json",
            data={
                "validation_config": json.dumps(
                    validation_config
                )
            },
        )

        with SessionLocal() as database_session:
            job = database_session.get(
                IngestionJob,
                job_id,
            )

            assert job is not None
            assert job.status == "completed"

            assert (
                job.validation_config[
                    "config_version"
                ]
                == "gene-validation-v1"
            )

            accepted_rows = database_session.scalars(
                select(AcceptedRecord).where(
                    AcceptedRecord.job_id == job_id
                )
            ).all()

            assert len(accepted_rows) == 1

            accepted_record = (
                accepted_rows[0].record_data
            )

            assert (
                accepted_record["gene_id"]
                == "GENE-001"
            )
            assert accepted_record["score"] == 2.5
            assert isinstance(
                accepted_record["score"],
                float,
            )

    finally:
        cleanup_ingestion_job(job_id)
