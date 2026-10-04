import json
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.files import get_storage_service
from app.database.connection import SessionLocal
from app.main import app
from app.models.database_models import (
    Dataset,
    FileAsset,
    IngestionJob,
)
from app.services.storage_service import (
    StorageError,
)
from app.tasks.ingestion_tasks import (
    process_ingestion_job,
)

client = TestClient(app)

ADMIN_HEADERS = {
    "Authorization": "Bearer admin-local-test-token"
}


class FakeStorageService:
    def __init__(
        self,
        fail_on_suffix: str | None = None,
    ):
        self.objects = {}
        self.fail_on_suffix = fail_on_suffix

    @staticmethod
    def normalise_storage_key(
        storage_key,
    ):
        if storage_key.startswith("s3://"):
            return storage_key.split(
                "/",
                3,
            )[-1]

        return storage_key

    def store_stream(
        self,
        stream,
        storage_key,
        chunk_size=1024 * 1024,
    ):
        del chunk_size

        if (
            self.fail_on_suffix is not None
            and storage_key.endswith(
                self.fail_on_suffix
            )
        ):
            raise StorageError(
                "forced result upload failure"
            )

        self.objects[storage_key] = stream.read()
        stream.seek(0)

        return f"s3://test-bucket/{storage_key}"

    def download_to_stream(
        self,
        storage_key,
        output_stream,
    ):
        storage_key = self.normalise_storage_key(
            storage_key
        )

        if storage_key not in self.objects:
            raise StorageError(
                f"object not found: {storage_key}"
            )

        output_stream.write(
            self.objects[storage_key]
        )
        output_stream.seek(0)

    def delete_object(
        self,
        storage_key,
    ):
        if storage_key.startswith("s3://"):
            storage_key = storage_key.split(
                "/",
                3,
            )[-1]

        self.objects.pop(
            storage_key,
            None,
        )


def test_api_stores_raw_upload_in_object_storage():
    storage = FakeStorageService()

    app.dependency_overrides[
        get_storage_service
    ] = lambda: storage

    unique_name = (
        f"e2e_storage_{uuid4().hex}"
    )

    filename = f"{unique_name}.json"

    content = b"""[
        {
        "variant_id": "rs-storage-1",
        "chromosome": "1",
        "position": 12345,
        "p_value": 0.05,
        "active": true,
        "note": null
        }
    ]"""

    dataset_id = None

    try:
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
                        "application/json",
                    )
                },
            )

        assert response.status_code == 202

        response_data = response.json()
        job_id = response_data["job_id"]

        assert response_data["status"] == "queued"

        queue_task.assert_called_once_with(job_id)

        with patch(
            "app.tasks.ingestion_tasks."
            "_get_storage_service",
            return_value=storage,
        ):
            worker_result = (
                process_ingestion_job.run(job_id)
            )

        assert worker_result["status"] == "completed"

        assert len(storage.objects) == 3

        raw_keys = [
            storage_key
            for storage_key in storage.objects
            if storage_key.startswith("raw/")
        ]

        assert len(raw_keys) == 1

        raw_storage_key = raw_keys[0]

        assert raw_storage_key.endswith(".json")
        assert (
            storage.objects[raw_storage_key]
            == content
        )

        accepted_output_key = (
            f"results/{job_id}/accepted.ndjson"
        )

        rejected_output_key = (
            f"results/{job_id}/rejected.ndjson"
        )

        assert set(storage.objects) == {
            raw_storage_key,
            accepted_output_key,
            rejected_output_key,
        }

        accepted_lines = (
            storage.objects[
                accepted_output_key
            ]
            .decode("utf-8")
            .splitlines()
        )

        assert len(accepted_lines) == 1

        accepted_result = json.loads(
            accepted_lines[0]
        )

        assert accepted_result["record_index"] == 1
        assert (
            accepted_result["record_data"][
                "variant_id"
            ]
            == "rs-storage-1"
        )

        assert (
            storage.objects[
                rejected_output_key
            ]
            == b""
        )

        with SessionLocal() as database_session:
            dataset = database_session.scalars(
                select(Dataset).where(
                    Dataset.name == unique_name
                )
            ).one()

            dataset_id = dataset.id

            file_asset = database_session.scalars(
                select(FileAsset).where(
                    FileAsset.dataset_id
                    == dataset.id
                )
            ).one()

            assert file_asset.stored_filename.endswith(
                raw_storage_key
            )

            job = database_session.scalars(
                select(IngestionJob).where(
                    IngestionJob.file_id
                    == file_asset.id
                )
            ).one()

            assert job.status == "completed"
            assert (
                job.accepted_output_location
                == accepted_output_key
            )
            assert (
                job.rejected_output_location
                == rejected_output_key
            )

    finally:
        app.dependency_overrides.pop(
            get_storage_service,
            None,
        )

        if dataset_id is not None:
            with SessionLocal() as database_session:
                dataset = database_session.get(
                    Dataset,
                    dataset_id,
                )

                if dataset is not None:
                    database_session.delete(dataset)
                    database_session.commit()


def test_database_failure_removes_raw_storage_object(
    monkeypatch,
):
    storage = FakeStorageService()

    app.dependency_overrides[
        get_storage_service
    ] = lambda: storage

    unique_name = (
        f"e2e_orphan_{uuid4().hex}"
    )

    content = b"""[
        {
        "variant_id": "rs-orphan-1",
        "chromosome": "1",
        "position": 12345,
        "p_value": 0.05
        }
    ]"""

    def force_database_failure(*args, **kwargs):
        raise RuntimeError(
            "forced database failure"
        )

    monkeypatch.setattr(
        "app.services.async_upload_service."
        "create_dataset",
        force_database_failure,
    )

    failure_client = TestClient(
        app,
        raise_server_exceptions=False,
    )

    try:
        response = failure_client.post(
            "/api/files/upload",
            headers=ADMIN_HEADERS,
            files={
                "file": (
                    f"{unique_name}.json",
                    content,
                    "application/json",
                )
            },
        )

        assert response.status_code == 500
        assert response.json() == {
            "detail": "Ingestion setup failed"
        }

        # The raw upload was stored before database
        # setup, so it must be removed after failure.
        assert storage.objects == {}

    finally:
        app.dependency_overrides.pop(
            get_storage_service,
            None,
        )



def test_lock_timeout_removes_current_raw_storage_object(
    monkeypatch,
):
    storage = FakeStorageService()

    app.dependency_overrides[
        get_storage_service
    ] = lambda: storage

    class TimeoutScopedUploadLock:
        def __init__(self, **kwargs):
            del kwargs

        async def acquire(self):
            raise TimeoutError(
                "forced upload lock timeout"
            )

        def release(self):
            raise AssertionError(
                "release must not run for an unacquired lock"
            )

    monkeypatch.setattr(
        "app.services.async_upload_service."
        "PostgresScopedUploadLock",
        TimeoutScopedUploadLock,
    )

    failure_client = TestClient(
        app,
        raise_server_exceptions=False,
    )

    unique_name = (
        f"e2e_lock_timeout_{uuid4().hex}"
    )

    content = b"""[
        {
            "variant_id": "rs-lock-timeout-1",
            "chromosome": "1",
            "position": 12345,
            "p_value": 0.05
        }
    ]"""

    try:
        response = failure_client.post(
            "/api/files/upload",
            headers=ADMIN_HEADERS,
            files={
                "file": (
                    f"{unique_name}.json",
                    content,
                    "application/json",
                )
            },
        )

        assert response.status_code == 503
        assert response.json() == {
            "detail": "Upload is temporarily unavailable"
        }

        # The raw object belongs only to this failed request
        # and must not remain orphaned.
        assert storage.objects == {}

    finally:
        app.dependency_overrides.pop(
            get_storage_service,
            None,
        )


def test_lock_cleanup_failure_does_not_mask_lock_error(
    monkeypatch,
    caplog,
):
    storage = FakeStorageService()

    app.dependency_overrides[
        get_storage_service
    ] = lambda: storage

    class TimeoutScopedUploadLock:
        def __init__(self, **kwargs):
            del kwargs

        async def acquire(self):
            raise TimeoutError(
                "forced upload lock timeout"
            )

        def release(self):
            raise AssertionError(
                "release must not run for an unacquired lock"
            )

    monkeypatch.setattr(
        "app.services.async_upload_service."
        "PostgresScopedUploadLock",
        TimeoutScopedUploadLock,
    )

    def fail_cleanup(storage_key):
        del storage_key
        raise StorageError(
            "forced raw cleanup failure"
        )

    monkeypatch.setattr(
        storage,
        "delete_object",
        fail_cleanup,
    )

    failure_client = TestClient(
        app,
        raise_server_exceptions=False,
    )

    unique_name = (
        f"e2e_lock_cleanup_failure_{uuid4().hex}"
    )

    content = b"""[
        {
            "variant_id": "rs-lock-cleanup-1",
            "chromosome": "1",
            "position": 12345,
            "p_value": 0.05
        }
    ]"""

    try:
        with caplog.at_level(
            "ERROR",
            logger=(
                "app.services."
                "async_upload_service"
            ),
        ):
            response = failure_client.post(
                "/api/files/upload",
                headers=ADMIN_HEADERS,
                files={
                    "file": (
                        f"{unique_name}.json",
                        content,
                        "application/json",
                    )
                },
            )

        # Cleanup failure must not replace the
        # original lock-acquisition response.
        assert response.status_code == 503
        assert response.json() == {
            "detail": "Upload is temporarily unavailable"
        }

        assert (
            "Failed to remove raw upload after "
            "upload lock acquisition failure"
            in caplog.text
        )

    finally:
        app.dependency_overrides.pop(
            get_storage_service,
            None,
        )


def test_upload_openapi_duplicate_response_is_status_neutral():
    schema = app.openapi()

    description = (
        schema["paths"]["/api/files/upload"]
        ["post"]["responses"]["200"]["description"]
    )

    assert description == (
        "An identical ingestion already exists"
    )

def test_result_upload_failure_removes_partial_result():
    storage = FakeStorageService(
        fail_on_suffix="rejected.ndjson"
    )

    app.dependency_overrides[
        get_storage_service
    ] = lambda: storage

    unique_name = (
        f"e2e_result_failure_{uuid4().hex}"
    )

    content = b"""[
        {
        "variant_id": "rs-result-failure",
        "chromosome": "1",
        "position": 12345,
        "p_value": 0.05
        }
    ]"""

    failure_client = TestClient(
        app,
        raise_server_exceptions=False,
    )

    dataset_id = None

    try:
        with patch(
            "app.services.async_upload_service."
            "process_ingestion_job.delay"
        ) as queue_task:
            response = failure_client.post(
                "/api/files/upload",
                headers=ADMIN_HEADERS,
                files={
                    "file": (
                        f"{unique_name}.json",
                        content,
                        "application/json",
                    )
                },
            )

        assert response.status_code == 202

        response_data = response.json()
        job_id = response_data["job_id"]

        queue_task.assert_called_once_with(job_id)

        with patch(
            "app.tasks.ingestion_tasks."
            "_get_storage_service",
            return_value=storage,
        ):
            worker_result = (
                process_ingestion_job.run(job_id)
            )

        assert worker_result["status"] == "failed"
        assert (
            worker_result["message"]
            == "Worker processing failed"
        )

        raw_keys = [
            storage_key
            for storage_key in storage.objects
            if storage_key.startswith("raw/")
        ]

        result_keys = [
            storage_key
            for storage_key in storage.objects
            if storage_key.startswith("results/")
        ]

        # The raw object remains available for retry.
        assert len(raw_keys) == 1

        # The accepted result was uploaded first but
        # must be removed when rejected upload fails.
        assert result_keys == []

        with SessionLocal() as database_session:
            dataset = database_session.scalars(
                select(Dataset).where(
                    Dataset.name == unique_name
                )
            ).one()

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
                job.error_message
                == "Worker processing failed"
            )
            assert (
                job.accepted_output_location
                is None
            )
            assert (
                job.rejected_output_location
                is None
            )

    finally:
        app.dependency_overrides.pop(
            get_storage_service,
            None,
        )

        if dataset_id is not None:
            with SessionLocal() as database_session:
                dataset = database_session.get(
                    Dataset,
                    dataset_id,
                )

                if dataset is not None:
                    database_session.delete(dataset)
                    database_session.commit()


def test_identical_retry_reuses_single_raw_storage_object():
    storage = FakeStorageService()

    app.dependency_overrides[
        get_storage_service
    ] = lambda: storage

    unique_name = (
        f"w9_raw_reuse_{uuid4().hex}"
    )
    filename = f"{unique_name}.json"

    content = (
        b'[{"variant_id":"rs-w9-reuse",'
        b'"chromosome":"1","position":100,'
        b'"p_value":0.01}]'
    )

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
                        "application/json",
                    )
                },
            )

        assert first_response.status_code == 202

        first_job_id = first_response.json()["job_id"]

        first_queue.assert_called_once_with(
            first_job_id
        )

        raw_keys = [
            key
            for key in storage.objects
            if key.startswith("raw/")
        ]

        assert len(raw_keys) == 1

        original_raw_key = raw_keys[0]

        assert (
            storage.objects[original_raw_key]
            == content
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

            # A failed job is retryable rather than reusable
            # as a duplicate, so the second upload creates
            # another job while reusing the same raw file.
            first_job.status = "failed"
            database_session.commit()

        with patch(
            "app.services.async_upload_service."
            "process_ingestion_job.delay"
        ) as second_queue:
            second_response = client.post(
                "/api/files/upload",
                headers=ADMIN_HEADERS,
                files={
                    "file": (
                        filename,
                        content,
                        "application/json",
                    )
                },
            )

        assert second_response.status_code == 202

        second_job_id = second_response.json()["job_id"]

        assert second_job_id != first_job_id

        second_queue.assert_called_once_with(
            second_job_id
        )

        raw_keys = [
            key
            for key in storage.objects
            if key.startswith("raw/")
        ]

        # The second request temporarily stores another
        # object, but it must be removed after the existing
        # FileAsset/raw object is selected for reuse.
        assert raw_keys == [original_raw_key]

        assert (
            storage.objects[original_raw_key]
            == content
        )

        with SessionLocal() as database_session:
            file_assets = database_session.scalars(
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

            assert len(file_assets) == 1
            assert len(jobs) == 2

            assert {
                str(job.job_id)
                for job in jobs
            } == {
                first_job_id,
                second_job_id,
            }

            assert {
                job.file_id
                for job in jobs
            } == {
                file_assets[0].id
            }

    finally:
        app.dependency_overrides.pop(
            get_storage_service,
            None,
        )

        if dataset_id is not None:
            with SessionLocal() as database_session:
                dataset = database_session.get(
                    Dataset,
                    dataset_id,
                )

                if dataset is not None:
                    database_session.delete(dataset)
                    database_session.commit()
