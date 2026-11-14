import asyncio
import hashlib
from pathlib import Path

import httpx
import pytest

from app.services.google_drive_import_service import (
    GoogleDriveImportError,
    retrieve_and_store_drive_file,
)
from app.services.storage_service import LocalStorageService


def make_client(
    *,
    filename="variants.json",
    mime_type="application/json",
    content=b'{"variant_id":"rs123"}',
    metadata_status=200,
    download_status=200,
):
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("alt") == "media":
            return httpx.Response(
                download_status,
                content=content,
                request=request,
            )

        return httpx.Response(
            metadata_status,
            json={
                "id": "drive-file-123",
                "name": filename,
                "mimeType": mime_type,
                "size": str(len(content)),
            },
            request=request,
        )

    transport = httpx.MockTransport(handler)

    return httpx.AsyncClient(
        transport=transport,
        base_url="https://www.googleapis.com",
    )


def test_drive_import_stores_bytes_and_checksum(tmp_path):
    content = b'{"variant_id":"rs123"}'

    client = make_client(content=content)
    storage = LocalStorageService(tmp_path)

    result = asyncio.run(
        retrieve_and_store_drive_file(
            file_id="drive-file-123",
            access_token="temporary-google-token",
            storage_service=storage,
            client=client,
        )
    )

    asyncio.run(client.aclose())

    assert result["source_type"] == "google_drive"
    assert result["source_file_id"] == "drive-file-123"
    assert result["original_filename"] == "variants.json"
    assert result["source_format"] == "json"
    assert result["size_bytes"] == len(content)
    assert result["sha256"] == hashlib.sha256(
        content
    ).hexdigest()

    stored_file = (
        Path(tmp_path)
        / result["storage_key"]
    )

    assert stored_file.exists()
    assert stored_file.read_bytes() == content

    assert "access_token" not in result
    assert "temporary-google-token" not in str(result)


@pytest.mark.parametrize(
    ("status_code", "message"),
    [
        (401, "authorization expired"),
        (403, "access was denied"),
        (404, "not found"),
    ],
)
def test_drive_metadata_access_failures(
    tmp_path,
    status_code,
    message,
):
    client = make_client(
        metadata_status=status_code
    )

    storage = LocalStorageService(tmp_path)

    with pytest.raises(
        GoogleDriveImportError,
        match=message,
    ):
        asyncio.run(
            retrieve_and_store_drive_file(
                file_id="drive-file-123",
                access_token="temporary-google-token",
                storage_service=storage,
                client=client,
            )
        )

    asyncio.run(client.aclose())


def test_drive_import_rejects_unsupported_type(tmp_path):
    client = make_client(
        filename="malware.exe",
        mime_type="application/octet-stream",
        content=b"danger",
    )

    storage = LocalStorageService(tmp_path)

    with pytest.raises(Exception):
        asyncio.run(
            retrieve_and_store_drive_file(
                file_id="drive-file-123",
                access_token="temporary-google-token",
                storage_service=storage,
                client=client,
            )
        )

    asyncio.run(client.aclose())


def test_drive_import_rejects_oversized_file(tmp_path):
    content = b"123456"

    client = make_client(
        content=content
    )

    storage = LocalStorageService(tmp_path)

    with pytest.raises(
        GoogleDriveImportError,
        match="maximum size",
    ):
        asyncio.run(
            retrieve_and_store_drive_file(
                file_id="drive-file-123",
                access_token="temporary-google-token",
                storage_service=storage,
                client=client,
                max_file_bytes=5,
            )
        )

    asyncio.run(client.aclose())


def test_drive_import_rejects_empty_file(tmp_path):
    client = make_client(
        content=b"",
    )

    storage = LocalStorageService(tmp_path)

    with pytest.raises(
        GoogleDriveImportError,
        match="empty",
    ):
        asyncio.run(
            retrieve_and_store_drive_file(
                file_id="drive-file-123",
                access_token="temporary-google-token",
                storage_service=storage,
                client=client,
            )
        )

    asyncio.run(client.aclose())


def test_drive_import_requires_file_id(tmp_path):
    storage = LocalStorageService(tmp_path)

    with pytest.raises(
        GoogleDriveImportError,
        match="identifier is required",
    ):
        asyncio.run(
            retrieve_and_store_drive_file(
                file_id="",
                access_token="temporary-google-token",
                storage_service=storage,
            )
        )


def test_drive_import_requires_authorization(tmp_path):
    storage = LocalStorageService(tmp_path)

    with pytest.raises(
        GoogleDriveImportError,
        match="authorization is required",
    ):
        asyncio.run(
            retrieve_and_store_drive_file(
                file_id="drive-file-123",
                access_token="",
                storage_service=storage,
            )
        )


def test_drive_download_failure_does_not_store_partial_file(tmp_path):
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("alt") == "media":
            raise httpx.ReadError(
                "interrupted transfer",
                request=request,
            )

        return httpx.Response(
            200,
            json={
                "id": "drive-file-123",
                "name": "variants.json",
                "mimeType": "application/json",
                "size": "100",
            },
            request=request,
        )

    client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler)
    )

    storage = LocalStorageService(tmp_path)

    with pytest.raises(
        GoogleDriveImportError,
        match="interrupted",
    ):
        asyncio.run(
            retrieve_and_store_drive_file(
                file_id="drive-file-123",
                access_token="temporary-google-token",
                storage_service=storage,
                client=client,
            )
        )

    asyncio.run(client.aclose())

    assert list(Path(tmp_path).rglob("*")) == []


def test_drive_storage_failure_attempts_cleanup(tmp_path):
    class FailingStorage:
        def __init__(self):
            self.deleted = []

        def store_stream(
            self,
            stream,
            storage_key,
            chunk_size=1024 * 1024,
        ):
            del stream
            del chunk_size
            raise RuntimeError("forced storage failure")

        def delete_object(self, storage_key):
            self.deleted.append(storage_key)

        def download_to_stream(
            self,
            storage_key,
            output_stream,
            chunk_size=1024 * 1024,
        ):
            raise NotImplementedError

    client = make_client()

    storage = FailingStorage()

    with pytest.raises(
        GoogleDriveImportError,
        match="could not be stored",
    ):
        asyncio.run(
            retrieve_and_store_drive_file(
                file_id="drive-file-123",
                access_token="temporary-google-token",
                storage_service=storage,
                client=client,
            )
        )

    asyncio.run(client.aclose())

    assert len(storage.deleted) == 1
    assert storage.deleted[0].startswith("raw/")


def test_drive_queue_adapter_passes_verified_metadata(
    tmp_path,
    monkeypatch,
):
    from types import SimpleNamespace

    from app.services import async_upload_service
    from app.services import ingestion_submission_file_service
    from app.services.google_drive_import_service import (
        retrieve_store_and_queue_drive_file,
    )

    queue_captured = {}
    link_captured = {}

    async def fake_queue(**kwargs):
        queue_captured.update(kwargs)

        return SimpleNamespace(
            job_id="job-drive-123",
            status="queued",
            duplicate=False,
        )

    def fake_link(**kwargs):
        link_captured.update(kwargs)

        return SimpleNamespace(
            id="submission-file-123",
            file_asset_id=77,
        )

    monkeypatch.setattr(
        async_upload_service,
        "create_and_queue_ingestion_scoped",
        fake_queue,
    )

    monkeypatch.setattr(
        ingestion_submission_file_service,
        "link_submission_file_to_job",
        fake_link,
    )

    content = b'{"variant_id":"rs123"}'
    client = make_client(content=content)
    storage = LocalStorageService(tmp_path)

    fake_session = object()
    fake_scope_reader = object()

    result = asyncio.run(
        retrieve_store_and_queue_drive_file(
            database_session=fake_session,
            submission_file_id="submission-file-123",
            file_id="drive-file-123",
            access_token="temporary-google-token",
            storage_service=storage,
            subject="user-123",
            scope_reader=fake_scope_reader,
            client=client,
        )
    )

    asyncio.run(client.aclose())

    assert result["upload_item_id"] == "submission-file-123"
    assert result["job_id"] == "job-drive-123"
    assert result["file_asset_id"] == 77
    assert result["status"] == "queued"
    assert result["duplicate"] is False
    assert result["source"] == "google_drive"
    assert result["drive_file_id"] == "drive-file-123"

    assert queue_captured["database_session"] is fake_session
    assert queue_captured["subject"] == "user-123"
    assert queue_captured["scope_reader"] is fake_scope_reader

    assert (
        queue_captured["original_filename"]
        == "variants.json"
    )

    assert queue_captured["file_size"] == len(content)

    assert queue_captured["checksum_sha256"] == (
        hashlib.sha256(content).hexdigest()
    )

    assert queue_captured["storage_service"] is storage

    assert (
        link_captured["submission_file_id"]
        == "submission-file-123"
    )
    assert link_captured["job_id"] == "job-drive-123"
    assert link_captured["intake_status"] == "queued"

    assert "temporary-google-token" not in str(result)


def test_drive_queue_adapter_propagates_versions(
    tmp_path,
    monkeypatch,
):
    from types import SimpleNamespace

    from app.services import async_upload_service
    from app.services import ingestion_submission_file_service
    from app.services.google_drive_import_service import (
        retrieve_store_and_queue_drive_file,
    )

    queue_captured = {}

    async def fake_queue(**kwargs):
        queue_captured.update(kwargs)

        return SimpleNamespace(
            job_id="job-drive-456",
            status="completed",
            duplicate=True,
        )

    def fake_link(**kwargs):
        return SimpleNamespace(
            id=kwargs["submission_file_id"],
            file_asset_id=88,
        )

    monkeypatch.setattr(
        async_upload_service,
        "create_and_queue_ingestion_scoped",
        fake_queue,
    )

    monkeypatch.setattr(
        ingestion_submission_file_service,
        "link_submission_file_to_job",
        fake_link,
    )

    client = make_client()
    storage = LocalStorageService(tmp_path)

    result = asyncio.run(
        retrieve_store_and_queue_drive_file(
            database_session=object(),
            submission_file_id="submission-file-456",
            file_id="drive-file-123",
            access_token="temporary-google-token",
            storage_service=storage,
            subject="user-123",
            scope_reader=object(),
            schema_configuration_version_id=(
                "schema-version-123"
            ),
            target_profile_version_id=(
                "profile-version-456"
            ),
            client=client,
        )
    )

    asyncio.run(client.aclose())

    assert result["duplicate"] is True
    assert result["file_asset_id"] == 88

    assert (
        queue_captured[
            "schema_configuration_version_id"
        ]
        == "schema-version-123"
    )

    assert (
        queue_captured[
            "target_profile_version_id"
        ]
        == "profile-version-456"
    )


def test_drive_queue_adapter_marks_access_failure(
    tmp_path,
    monkeypatch,
):
    from app.services import ingestion_submission_file_service
    from app.services.google_drive_import_service import (
        retrieve_store_and_queue_drive_file,
    )

    failure_captured = {}

    def fake_failure(**kwargs):
        failure_captured.update(kwargs)

    monkeypatch.setattr(
        ingestion_submission_file_service,
        "mark_submission_file_failure",
        fake_failure,
    )

    client = make_client(
        metadata_status=403,
    )

    storage = LocalStorageService(tmp_path)

    with pytest.raises(
        GoogleDriveImportError,
        match="access was denied",
    ):
        asyncio.run(
            retrieve_store_and_queue_drive_file(
                database_session=object(),
                submission_file_id="submission-file-denied",
                file_id="drive-file-denied",
                access_token="temporary-google-token",
                storage_service=storage,
                subject="user-123",
                scope_reader=object(),
                client=client,
            )
        )

    asyncio.run(client.aclose())

    assert (
        failure_captured["submission_file_id"]
        == "submission-file-denied"
    )
    assert (
        failure_captured["intake_status"]
        == "retrieval_failed"
    )
    assert (
        failure_captured["error_code"]
        == "FILE_ACCESS_DENIED"
    )

