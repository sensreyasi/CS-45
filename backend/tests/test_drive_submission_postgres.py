from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api import files as files_api
from app.database.connection import SessionLocal
from app.main import app
from app.models.database_models import (
    SchemaConfiguration,
    SchemaConfigurationVersion,
    TargetProfileModel,
    TargetProfileVersionModel,
)
from app.services.google_drive_import_service import (
    retrieve_store_and_queue_drive_file,
)
from app.services.storage_service import LocalStorageService


def _seed_configuration(session, label):
    config = SchemaConfiguration(
        id=str(uuid4()), name=label, created_by=label, is_active=True
    )
    profile = TargetProfileModel(
        id=str(uuid4()), name=label, created_by=label, is_active=True
    )
    session.add_all([config, profile])
    session.flush()

    schema_id = str(uuid4())
    profile_version_id = str(uuid4())
    session.add_all([
        SchemaConfigurationVersion(
            id=schema_id,
            configuration_id=config.id,
            version_number=1,
            format="CSV",
            delimiter=",",
            has_header=True,
            created_by=label,
            is_active=True,
        ),
        TargetProfileVersionModel(
            id=profile_version_id,
            profile_id=profile.id,
            version=1,
            target_kind="gene_summary",
            source_format="CSV",
            extraction_config={},
            fields=[{"name": "gene_symbol", "data_type": "string"}],
            mappings=[],
            validation_rules=[],
            is_active=True,
            created_by=label,
        ),
    ])
    session.commit()
    return schema_id, profile_version_id


def test_drive_submission_persists_child_and_per_file_failures(tmp_path, monkeypatch):
    monkeypatch.delenv("AUTH_JWT_SECRET", raising=False)
    monkeypatch.setenv("AUTH_ADMIN_TOKEN", "admin-local-test-token")
    monkeypatch.setenv("AUTH_VIEWER_TOKEN", "viewer-local-test-token")

    label = f"drive-regression-{uuid4().hex}"
    verified_name = f"{label}.csv"
    csv_bytes = b"gene_symbol\nTESTGENE\n"
    google_calls = []
    headers = {"Authorization": "Bearer admin-local-test-token"}

    def google_response(request):
        drive_id = request.url.path.rsplit("/", 1)[-1]
        google_calls.append(drive_id)
        if drive_id == "denied-file":
            return httpx.Response(403)
        assert drive_id == "accessible-file", request.url
        if request.url.params.get("alt") == "media":
            return httpx.Response(200, content=csv_bytes)
        return httpx.Response(200, json={
            "id": drive_id,
            "name": verified_name,
            "mimeType": "text/csv",
            "size": str(len(csv_bytes)),
        })

    async def import_with_mock_google(**kwargs):
        transport = httpx.MockTransport(google_response)
        async with httpx.AsyncClient(transport=transport) as google:
            return await retrieve_store_and_queue_drive_file(client=google, **kwargs)

    with SessionLocal() as original_session:
        engine = original_session.get_bind()

    with engine.connect() as connection:
        transaction = connection.begin()

        def request_session():
            with Session(bind=connection, join_transaction_mode="create_savepoint") as db:
                yield db

        try:
            with Session(
                bind=connection, join_transaction_mode="create_savepoint"
            ) as db:
                schema_id, profile_version_id = _seed_configuration(db, label)

            monkeypatch.setitem(app.dependency_overrides, files_api.get_db, request_session)
            monkeypatch.setitem(
                app.dependency_overrides,
                files_api.get_storage_service,
                lambda: LocalStorageService(tmp_path),
            )
            monkeypatch.setitem(
                app.dependency_overrides,
                files_api.get_drive_submission_access_token,
                lambda: "mock-google-token",
            )

            selection = {
                "schema_configuration_version_id": schema_id,
                "target_profile_version_id": profile_version_id,
            }
            payload = {"files": [
                {**selection, "drive_file_id": "accessible-file", "filename": "picker.csv"},
                {**selection, "drive_file_id": "denied-file", "filename": "denied.csv"},
                {
                    **selection,
                    "drive_file_id": "missing-schema-file",
                    "filename": "missing.csv",
                    "schema_configuration_version_id": str(uuid4()),
                },
            ]}

            with (
                TestClient(app) as client,
                patch.object(
                    files_api,
                    "retrieve_store_and_queue_drive_file",
                    side_effect=import_with_mock_google,
                ),
                patch("app.services.async_upload_service.process_ingestion_job.delay")
                as dispatch,
            ):
                post = client.post(
                    "/api/files/submissions/drive", headers=headers, json=payload
                )
                assert post.status_code == 202, post.text
                parent = post.json()
                queued, denied, missing = parent["files"]

                assert queued["status"] == "queued", queued
                assert queued["file_id"] and queued["job_id"], queued
                assert queued["filename"] == verified_name, queued
                dispatch.assert_called_once_with(queued["job_id"])
                assert google_calls == ["accessible-file", "accessible-file", "denied-file"]

                get = client.get(
                    f"/api/files/submissions/{parent['parent_job_id']}", headers=headers
                )
                assert get.status_code == 200, get.text
                saved = {item["upload_item_id"]: item for item in get.json()["files"]}
                assert set(saved) == {
                    queued["upload_item_id"], denied["upload_item_id"],
                    missing["upload_item_id"],
                }
                for field in ("file_id", "job_id", "filename"):
                    assert saved[queued["upload_item_id"]][field] == queued[field]

                for item, code in [
                    (denied, "FILE_ACCESS_DENIED"),
                    (missing, "CONFIGURATION_UNAVAILABLE"),
                ]:
                    for result in (item, saved[item["upload_item_id"]]):
                        assert result["error"]["code"] == code, result
                        assert result["file_id"] is None and result["job_id"] is None
        finally:
            transaction.rollback()
