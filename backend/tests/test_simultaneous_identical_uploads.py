from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Lock
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.files import get_storage_service
from app.database.connection import SessionLocal
from app.main import app
from app.models.database_models import (
    AcceptedRecord,
    Dataset,
    FileAsset,
    IngestionJob,
    RejectedRecord,
)


class ThreadSafeFakeStorage:
    """
    Thread-safe fake object storage used to prove
    simultaneous/retry uploads do not duplicate objects.
    """

    def __init__(self):
        self.objects = {}
        self._lock = Lock()

    def store_stream(
        self,
        stream,
        storage_key,
        chunk_size=1024 * 1024,
    ):
        del chunk_size

        content = stream.read()
        stream.seek(0)

        with self._lock:
            self.objects[storage_key] = content

        return f"s3://test-bucket/{storage_key}"

    def delete_object(
        self,
        storage_key,
    ):
        with self._lock:
            self.objects.pop(
                storage_key,
                None,
            )


def cleanup_dataset(
    dataset_name: str,
) -> None:
    with SessionLocal() as database_session:
        datasets = database_session.scalars(
            select(Dataset).where(
                Dataset.name == dataset_name
            )
        ).all()

        for dataset in datasets:
            database_session.delete(dataset)

        database_session.commit()


def test_simultaneous_identical_uploads_reuse_same_job():
    storage = ThreadSafeFakeStorage()

    app.dependency_overrides[
        get_storage_service
    ] = lambda: storage

    dataset_name = (
        f"simultaneous_{uuid4().hex}"
    )

    filename = f"{dataset_name}.json"

    content = b"""[
    {
        "variant_id": "rs-concurrent-1",
        "chromosome": "1",
        "position": 12345,
        "p_value": 0.05,
        "active": true
    }
]"""

    barrier = Barrier(2)

    def upload_once():
        # Force both requests to reach the upload
        # operation at approximately the same time.
        barrier.wait()

        with TestClient(app) as client:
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

        return response

    try:
        with ThreadPoolExecutor(
            max_workers=2
        ) as executor:
            first_future = executor.submit(
                upload_once
            )

            second_future = executor.submit(
                upload_once
            )

            first_response = first_future.result(
                timeout=15
            )

            second_response = second_future.result(
                timeout=15
            )

        assert first_response.status_code == 200, first_response.text
        assert second_response.status_code == 200, second_response.text

        first_data = first_response.json()
        second_data = second_response.json()

        # Core race-condition requirement:
        # both identical requests reuse one job.
        assert (
            first_data["job_id"]
            == second_data["job_id"]
        )

        job_id = first_data["job_id"]

        assert first_data["status"] in {
            "completed",
            "completed_with_errors",
        }

        assert second_data["status"] in {
            "completed",
            "completed_with_errors",
        }

        with SessionLocal() as database_session:
            datasets = database_session.scalars(
                select(Dataset).where(
                    Dataset.name == dataset_name
                )
            ).all()

            assert len(datasets) == 1

            dataset = datasets[0]

            file_assets = database_session.scalars(
                select(FileAsset).where(
                    FileAsset.dataset_id
                    == dataset.id
                )
            ).all()

            # There must not be a second source file
            # row for the simultaneous duplicate.
            assert len(file_assets) == 1

            jobs = database_session.scalars(
                select(IngestionJob).where(
                    IngestionJob.file_id
                    == file_assets[0].id
                )
            ).all()

            assert len(jobs) == 1
            assert str(jobs[0].job_id) == job_id

            accepted_rows = database_session.scalars(
                select(AcceptedRecord).where(
                    AcceptedRecord.job_id
                    == job_id
                )
            ).all()

            rejected_rows = database_session.scalars(
                select(RejectedRecord).where(
                    RejectedRecord.job_id
                    == job_id
                )
            ).all()

            assert len(accepted_rows) == 1
            assert rejected_rows == []

            # Successful storage-enabled ingestion
            # should have:
            # 1 raw source object
            # 1 accepted output object
            # 1 rejected output object
            #
            # The simultaneous request must not
            # create another copy of any of them.
            assert len(storage.objects) == 3

            raw_keys = [
                key
                for key in storage.objects
                if key.startswith("raw/")
            ]

            assert len(raw_keys) == 1

            assert (
                jobs[0].accepted_output_location
                in storage.objects
            )

            assert (
                jobs[0].rejected_output_location
                in storage.objects
            )

    finally:
        app.dependency_overrides.pop(
            get_storage_service,
            None,
        )

        cleanup_dataset(
            dataset_name
        )


def test_completed_retry_does_not_duplicate_stored_outputs():
    storage = ThreadSafeFakeStorage()

    app.dependency_overrides[
        get_storage_service
    ] = lambda: storage

    dataset_name = (
        f"retry_storage_{uuid4().hex}"
    )

    filename = f"{dataset_name}.json"

    content = b"""[
    {
        "variant_id": "rs-retry-storage-1",
        "chromosome": "2",
        "position": 500,
        "p_value": 0.01
    }
]"""

    try:
        with TestClient(app) as client:
            first_response = client.post(
                "/api/files/upload",
                files={
                    "file": (
                        filename,
                        content,
                        "application/json",
                    )
                },
            )

            assert first_response.status_code == 200, first_response.text

            first_data = first_response.json()

            first_keys = set(
                storage.objects.keys()
            )

            assert len(first_keys) == 3

            second_response = client.post(
                "/api/files/upload",
                files={
                    "file": (
                        filename,
                        content,
                        "application/json",
                    )
                },
            )

            assert second_response.status_code == 200, second_response.text

            second_data = second_response.json()

        # Retry must reuse the completed job.
        assert (
            first_data["job_id"]
            == second_data["job_id"]
        )

        # Retry must not write any additional raw,
        # accepted or rejected output objects.
        assert (
            set(storage.objects.keys())
            == first_keys
        )

        assert len(storage.objects) == 3

        with SessionLocal() as database_session:
            datasets = database_session.scalars(
                select(Dataset).where(
                    Dataset.name == dataset_name
                )
            ).all()

            assert len(datasets) == 1

            file_assets = database_session.scalars(
                select(FileAsset).where(
                    FileAsset.dataset_id
                    == datasets[0].id
                )
            ).all()

            assert len(file_assets) == 1

            jobs = database_session.scalars(
                select(IngestionJob).where(
                    IngestionJob.file_id
                    == file_assets[0].id
                )
            ).all()

            assert len(jobs) == 1

    finally:
        app.dependency_overrides.pop(
            get_storage_service,
            None,
        )

        cleanup_dataset(
            dataset_name
        )
