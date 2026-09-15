import json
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


client = TestClient(app)


class FakeStorageService:
    def __init__(
        self,
        fail_on_suffix: str | None = None,
    ):
        self.objects = {}
        self.fail_on_suffix = fail_on_suffix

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

    def delete_object(
        self,
        storage_key,
    ):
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
        response = client.post(
            "/api/files/upload",
            files={
                "file": (
                    filename,
                    content,
                    "application/json",
                )
            },
        )

        assert response.status_code == 200

        response_data = response.json()
        job_id = response_data["job_id"]

        # One raw object and two result objects
        # must be stored.
        assert len(storage.objects) == 3

        raw_keys = [
            storage_key
            for storage_key in storage.objects
            if storage_key.startswith("raw/")
        ]

        assert len(raw_keys) == 1

        raw_storage_key = raw_keys[0]

        assert raw_storage_key.endswith(
            ".json"
        )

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

        assert accepted_result[
            "record_index"
        ] == 1

        assert (
            accepted_result[
                "record_data"
            ]["variant_id"]
            == "rs-storage-1"
        )

        # This input has no rejected records, so the
        # rejected result object is intentionally empty.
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

            assert (
                file_asset.stored_filename
                == raw_storage_key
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
        "app.services.ingestion_service."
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
            files={
                "file": (
                    f"{unique_name}.json",
                    content,
                    "application/json",
                )
            },
        )

        assert response.status_code == 500

        # Raw upload was stored first but must
        # be removed after database failure.
        assert storage.objects == {}

    finally:
        app.dependency_overrides.pop(
            get_storage_service,
            None,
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
        response = failure_client.post(
            "/api/files/upload",
            files={
                "file": (
                    f"{unique_name}.json",
                    content,
                    "application/json",
                )
            },
        )

        # Storage failures use the API's existing
        # service-unavailable contract.
        assert response.status_code == 503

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

        # The raw object belongs to the failed job and
        # remains available for auditing or retry.
        assert len(raw_keys) == 1

        # The accepted result was uploaded first, but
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
                "forced result upload failure"
                in job.error_message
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
                    database_session.delete(
                        dataset
                    )
                    database_session.commit()
