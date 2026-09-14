from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.files import get_storage_service
from app.database.connection import SessionLocal
from app.main import app
from app.models.database_models import (
    Dataset,
    FileAsset,
)


client = TestClient(app)


class FakeStorageService:
    def __init__(self):
        self.objects = {}

    def store_stream(
        self,
        stream,
        storage_key,
        chunk_size=1024 * 1024,
    ):
        del chunk_size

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

        assert len(storage.objects) == 1

        storage_key = next(
            iter(storage.objects)
        )

        assert storage_key.startswith("raw/")
        assert storage_key.endswith(".json")
        assert storage.objects[storage_key] == content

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
                == storage_key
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
