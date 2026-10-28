"""Target-version propagation through upload orchestration."""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

from app.services import async_upload_service as service

TARGET = "11111111-1111-4111-8111-111111111111"
SCHEMA = "22222222-2222-4222-8222-222222222222"


def test_target_version_reaches_job_creation_before_queue(monkeypatch):
    session = Mock()
    scope_reader = Mock()
    events = []
    dataset = SimpleNamespace(id=10)
    version = SimpleNamespace(id=20)
    file_asset = SimpleNamespace(id=30)

    duplicate_lookup = Mock(return_value=SimpleNamespace(
        dataset=dataset,
        completed_job=None,
    ))
    monkeypatch.setattr(
        service, "find_reusable_duplicate_in_owner_scope", duplicate_lookup
    )
    monkeypatch.setattr(
        service, "_find_dataset_version", Mock(return_value=version)
    )
    monkeypatch.setattr(
        service, "create_dataset_version", Mock(return_value=version)
    )
    monkeypatch.setattr(
        service, "_find_reusable_file_asset", Mock(return_value=file_asset)
    )

    def create_job(**kwargs):
        assert kwargs["target_profile_version_id"] == TARGET
        assert kwargs["schema_configuration_version_id"] == SCHEMA
        events.append(("created", kwargs["job_id"]))

    def queue(job_id):
        assert events == [("created", job_id)]
        events.append(("queued", job_id))

    monkeypatch.setattr(service, "create_ingestion_job", create_job)
    monkeypatch.setattr(
        service, "process_ingestion_job", SimpleNamespace(delay=queue)
    )
    monkeypatch.setattr(service, "emit_ingestion_audit_event", Mock())
    monkeypatch.setattr(service, "emit_schema_configuration_audit_event", Mock())

    result = service.create_and_queue_ingestion(
        database_session=session,
        original_filename="results.csv",
        stored_filename="test-upload",
        file_size=100,
        checksum_sha256="a" * 64,
        schema_configuration_version_id=SCHEMA,
        target_profile_version_id=TARGET,
        subject="test-owner",
        scope_reader=scope_reader,
    )

    assert not result.duplicate
    assert duplicate_lookup.call_args.kwargs[
        "target_profile_version_id"
    ] == TARGET
    assert events == [
        ("created", result.job_id),
        ("queued", result.job_id),
    ]


def test_scoped_upload_forwards_target_and_releases_lock(monkeypatch):
    events = []

    class Lock:
        def __init__(self, **kwargs):
            pass

        async def acquire(self):
            events.append("acquired")

        def release(self):
            events.append("released")

    expected = service.QueueIngestionResult(
        job_id="test-job", status="queued"
    )

    def create(**kwargs):
        assert kwargs["target_profile_version_id"] == TARGET
        assert kwargs["schema_configuration_version_id"] == SCHEMA
        assert events == ["acquired"]
        events.append("created")
        return expected

    monkeypatch.setattr(service, "PostgresScopedUploadLock", Lock)
    monkeypatch.setattr(service, "create_and_queue_ingestion", create)

    result = asyncio.run(service.create_and_queue_ingestion_scoped(
        database_session=Mock(),
        original_filename="results.csv",
        stored_filename="test-upload",
        file_size=100,
        checksum_sha256="a" * 64,
        subject="test-owner",
        scope_reader=Mock(),
        schema_configuration_version_id=SCHEMA,
        target_profile_version_id=TARGET,
    ))

    assert result is expected
    assert events == ["acquired", "created", "released"]
