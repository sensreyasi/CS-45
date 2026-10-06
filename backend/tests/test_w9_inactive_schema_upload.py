from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database.connection import SessionLocal
from app.main import app
from app.models.database_models import (
    Dataset,
    IngestionJob,
)
from app.models.database_models import (
    SchemaConfiguration as SchemaConfigurationRecord,
)
from app.models.database_models import (
    SchemaConfigurationVersion as SchemaConfigurationVersionRecord,
)
from app.schemas.schema_configuration import (
    CreateSchemaConfigurationRequest,
)
from app.services.database_service import fail_job
from app.services.schema_configuration_repository import (
    SqlAlchemySchemaConfigurationRepository,
)
from app.tasks.ingestion_tasks import process_ingestion_job

client = TestClient(app)

ADMIN_HEADERS = {
    "Authorization": "Bearer admin-local-test-token"
}
VIEWER_HEADERS = {
    "Authorization": "Bearer viewer-local-test-token"
}


def _schema_request(name: str) -> CreateSchemaConfigurationRequest:
    return CreateSchemaConfigurationRequest(
        name=name,
        description="Inactive selection regression schema",
        format="CSV",
        delimiter=",",
        has_header=True,
        encoding="utf-8",
        fields=[
            {
                "source_name": "sample_id",
                "target_name": "sample_id",
                "data_type": "string",
                "required": True,
                "nullable": False,
            }
        ],
        validation_rules=[],
        transformations=[],
    )


def _remove_test_records(
    *,
    configuration_id,
    dataset_id: int | None = None,
) -> None:
    with SessionLocal() as database_session:
        database_session.rollback()

        if dataset_id is not None:
            dataset = database_session.get(
                Dataset,
                dataset_id,
            )
            if dataset is not None:
                database_session.delete(dataset)
                database_session.flush()

        configuration = database_session.get(
            SchemaConfigurationRecord,
            str(configuration_id),
        )
        if configuration is not None:
            database_session.delete(configuration)

        database_session.commit()


def test_production_upload_rejects_deactivated_configuration(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv(
        "LOCAL_STORAGE_DIRECTORY",
        str(tmp_path),
    )

    configuration_id = None
    dataset_id = None
    dataset_name = (
        f"inactive-upload-{uuid4().hex}"
    )

    try:
        with SessionLocal() as database_session:
            repository = (
                SqlAlchemySchemaConfigurationRepository(
                    database_session
                )
            )
            configuration = (
                repository.create_configuration(
                    principal_sub="local-admin",
                    request=_schema_request(
                        f"inactive-config-{uuid4().hex}"
                    ),
                )
            )
            configuration_id = configuration.id
            selected_version_id = (
                configuration.active_version_id
            )

            version_record = database_session.get(
                SchemaConfigurationVersionRecord,
                str(selected_version_id),
            )
            assert version_record is not None
            assert version_record.is_active is True

            repository.set_configuration_active(
                principal_sub="local-admin",
                configuration_id=configuration.id,
                is_active=False,
            )

            inactive_configuration = database_session.get(
                SchemaConfigurationRecord,
                str(configuration.id),
            )
            unchanged_version = database_session.get(
                SchemaConfigurationVersionRecord,
                str(selected_version_id),
            )
            assert inactive_configuration is not None
            assert inactive_configuration.is_active is False
            assert unchanged_version is not None
            assert unchanged_version.is_active is True

        content = b"sample_id\nS1\n"

        with patch(
            "app.services.async_upload_service."
            "process_ingestion_job.delay"
        ) as queue_task:
            response = client.post(
                "/api/files/upload",
                headers=ADMIN_HEADERS,
                data={
                    "schema_configuration_version_id": (
                        str(selected_version_id)
                    )
                },
                files={
                    "file": (
                        f"{dataset_name}.csv",
                        content,
                        "text/csv",
                    )
                },
            )

        assert response.status_code == 409
        assert response.json() == {
            "detail": "Schema configuration is inactive"
        }
        queue_task.assert_not_called()

        with SessionLocal() as database_session:
            jobs = database_session.scalars(
                select(IngestionJob).where(
                    IngestionJob.schema_configuration_version_id
                    == str(selected_version_id)
                )
            ).all()
            assert jobs == []

            dataset = database_session.scalar(
                select(Dataset).where(
                    Dataset.name == dataset_name
                )
            )
            assert dataset is None

    finally:
        if configuration_id is not None:
            _remove_test_records(
                configuration_id=configuration_id,
                dataset_id=dataset_id,
            )


def test_viewer_cannot_probe_inactive_schema_upload_selection():
    with patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay"
    ) as queue_task:
        response = client.post(
            "/api/files/upload",
            headers=VIEWER_HEADERS,
            data={
                "schema_configuration_version_id": (
                    str(uuid4())
                )
            },
            files={
                "file": (
                    "viewer-probe.csv",
                    b"sample_id\nS1\n",
                    "text/csv",
                )
            },
        )

    assert response.status_code == 403
    assert response.json() == {
        "detail": "Insufficient permissions"
    }
    queue_task.assert_not_called()


def test_unauthenticated_caller_cannot_probe_schema_selection():
    with patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay"
    ) as queue_task:
        response = client.post(
            "/api/files/upload",
            data={
                "schema_configuration_version_id": (
                    str(uuid4())
                )
            },
            files={
                "file": (
                    "anonymous-probe.csv",
                    b"sample_id\nS1\n",
                    "text/csv",
                )
            },
        )

    assert response.status_code == 401
    queue_task.assert_not_called()


def test_existing_job_retry_keeps_version_after_deactivation(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv(
        "LOCAL_STORAGE_DIRECTORY",
        str(tmp_path),
    )

    configuration_id = None
    dataset_id = None
    dataset_name = (
        f"inactive-retry-{uuid4().hex}"
    )

    try:
        with SessionLocal() as database_session:
            repository = (
                SqlAlchemySchemaConfigurationRepository(
                    database_session
                )
            )
            configuration = (
                repository.create_configuration(
                    principal_sub="local-admin",
                    request=_schema_request(
                        f"retry-config-{uuid4().hex}"
                    ),
                )
            )
            configuration_id = configuration.id
            selected_version_id = (
                configuration.active_version_id
            )

        content = b"sample_id\nS1\n"

        with patch(
            "app.services.async_upload_service."
            "process_ingestion_job.delay"
        ) as initial_queue:
            upload_response = client.post(
                "/api/files/upload",
                headers=ADMIN_HEADERS,
                data={
                    "schema_configuration_version_id": (
                        str(selected_version_id)
                    )
                },
                files={
                    "file": (
                        f"{dataset_name}.csv",
                        content,
                        "text/csv",
                    )
                },
            )

        assert upload_response.status_code == 202
        job_id = upload_response.json()["job_id"]
        initial_queue.assert_called_once_with(job_id)

        with SessionLocal() as database_session:
            job = database_session.get(
                IngestionJob,
                job_id,
            )
            assert job is not None
            assert (
                job.schema_configuration_version_id
                == str(selected_version_id)
            )
            dataset_id = job.file_asset.dataset_id

            repository = (
                SqlAlchemySchemaConfigurationRepository(
                    database_session
                )
            )
            repository.set_configuration_active(
                principal_sub="local-admin",
                configuration_id=configuration_id,
                is_active=False,
            )

            version_for_job = (
                repository.get_configuration_version_for_job(
                    selected_version_id
                )
            )
            assert version_for_job is not None
            assert version_for_job.id == selected_version_id

        with patch(
            "app.services.async_upload_service."
            "process_ingestion_job.delay"
        ) as duplicate_queue:
            duplicate_response = client.post(
                "/api/files/upload",
                headers=ADMIN_HEADERS,
                data={
                    "schema_configuration_version_id": (
                        str(selected_version_id)
                    )
                },
                files={
                    "file": (
                        f"{dataset_name}.csv",
                        content,
                        "text/csv",
                    )
                },
            )

        assert duplicate_response.status_code == 409
        duplicate_queue.assert_not_called()

        with SessionLocal() as database_session:
            fail_job(
                database_session=database_session,
                job_id=job_id,
                error_message="retry regression setup",
            )

        with patch(
            "app.api.ingestions."
            "process_ingestion_job.delay"
        ) as retry_queue:
            retry_response = client.post(
                f"/api/v1/ingestions/{job_id}/retry",
                headers=ADMIN_HEADERS,
            )

        assert retry_response.status_code == 200
        assert retry_response.json()["job_id"] == job_id
        assert retry_response.json()["status"] == "queued"
        retry_queue.assert_called_once_with(job_id)

        process_ingestion_job.run(job_id)

        with SessionLocal() as database_session:
            completed_job = database_session.get(
                IngestionJob,
                job_id,
            )
            assert completed_job is not None
            assert completed_job.status == "completed"
            assert (
                completed_job.schema_configuration_version_id
                == str(selected_version_id)
            )
            assert completed_job.accepted_records == 1
            assert completed_job.rejected_records == 0

    finally:
        if configuration_id is not None:
            _remove_test_records(
                configuration_id=configuration_id,
                dataset_id=dataset_id,
            )
