import io
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import select

from app.database.connection import SessionLocal
from app.models.database_models import (
    Dataset,
    IngestionJob,
)
from app.services.checkpoint_service import (
    prepare_job_retry,
)
from app.services.database_service import (
    complete_job,
    create_dataset,
    create_file_asset,
    create_ingestion_job,
    fail_job,
)
from app.services.dataset_scoped_duplicate_service import (
    find_reusable_duplicate_in_owner_scope,
)
from app.services.result_storage_service import (
    store_result_streams,
)
from app.services.storage_service import StorageError


class FakeDatasetScopeReader:
    def __init__(
        self,
        owner_by_dataset_id: dict[int, str],
    ):
        self.owner_by_dataset_id = (
            owner_by_dataset_id
        )

    def get_dataset_owner_sub(
        self,
        dataset_id: int,
    ) -> str | None:
        return self.owner_by_dataset_id.get(
            dataset_id
        )


class RetryStorage:
    """
    Small MinIO/S3 test double.

    Object keys behave like object-storage keys:
    writing the same key replaces it instead of
    creating another object.
    """

    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.deleted_keys: list[str] = []
        self.fail_rejected_once = False

    def store_stream(
        self,
        stream,
        storage_key,
        chunk_size=1024 * 1024,
    ):
        del chunk_size

        if (
            self.fail_rejected_once
            and storage_key.endswith(
                "rejected.ndjson"
            )
        ):
            self.fail_rejected_once = False
            raise StorageError(
                "forced rejected output failure"
            )

        self.objects[storage_key] = stream.read()
        stream.seek(0)

        return storage_key

    def delete_object(
        self,
        storage_key,
    ):
        self.deleted_keys.append(
            storage_key
        )

        self.objects.pop(
            storage_key,
            None,
        )


def checksum(
    value: str,
) -> str:
    return sha256(
        value.encode("utf-8")
    ).hexdigest()


def cleanup_dataset(
    dataset_id: int | None,
) -> None:
    if dataset_id is None:
        return

    with SessionLocal() as database_session:
        dataset = database_session.get(
            Dataset,
            dataset_id,
        )

        if dataset is not None:
            database_session.delete(dataset)
            database_session.commit()


def create_retry_test_job(
    database_session,
):
    dataset = create_dataset(
        database_session=database_session,
        name=(
            f"w8-retry-{uuid4().hex}"
        ),
    )

    file_asset = create_file_asset(
        database_session=database_session,
        dataset_id=dataset.id,
        original_filename="retry.json",
        stored_filename=(
            f"raw/{uuid4().hex}.json"
        ),
        file_size=123,
        checksum_sha256=checksum(
            "retry-content"
        ),
    )

    job_id = str(uuid4())

    create_ingestion_job(
        database_session=database_session,
        job_id=job_id,
        file_id=file_asset.id,
        status="queued",
    )

    return (
        dataset,
        file_asset,
        job_id,
    )


def test_failed_job_remains_retryable_not_duplicate():
    database_session = SessionLocal()
    dataset_id = None

    try:
        (
            dataset,
            file_asset,
            job_id,
        ) = create_retry_test_job(
            database_session
        )

        dataset_id = dataset.id

        fail_job(
            database_session=database_session,
            job_id=job_id,
            error_message=(
                "forced first attempt failure"
            ),
        )

        scope_reader = FakeDatasetScopeReader(
            {
                dataset.id:
                    "viewer-a-sub",
            }
        )

        result = (
            find_reusable_duplicate_in_owner_scope(
                database_session=database_session,
                dataset_name=dataset.name,
                checksum_sha256=(
                    file_asset.checksum_sha256
                ),
                subject="viewer-a-sub",
                scope_reader=scope_reader,
            )
        )

        assert result.dataset is not None

        # Failed jobs must not be returned as
        # reusable duplicates.
        assert result.completed_job is None

        retry_job = prepare_job_retry(
            database_session=database_session,
            job_id=job_id,
        )

        assert str(retry_job.job_id) == job_id
        assert retry_job.status == "queued"
        assert retry_job.retry_count == 1

    finally:
        database_session.close()
        cleanup_dataset(dataset_id)


def test_retry_same_job_has_one_db_job_and_one_output_set():
    database_session = SessionLocal()
    dataset_id = None
    storage = RetryStorage()

    try:
        (
            dataset,
            file_asset,
            job_id,
        ) = create_retry_test_job(
            database_session
        )

        dataset_id = dataset.id

        fail_job(
            database_session=database_session,
            job_id=job_id,
            error_message=(
                "forced worker failure"
            ),
        )

        # Simulate a first result-storage attempt
        # where accepted succeeds but rejected fails.
        storage.fail_rejected_once = True

        try:
            store_result_streams(
                storage_service=storage,
                job_id=job_id,
                accepted_output=io.BytesIO(
                    b'{"record_index":1}\n'
                ),
                rejected_output=io.BytesIO(),
            )
        except StorageError:
            pass
        else:
            raise AssertionError(
                "Expected result storage failure"
            )

        # The accepted object from the partial
        # attempt must have been removed.
        assert storage.objects == {}

        accepted_key = (
            f"results/{job_id}/"
            "accepted.ndjson"
        )

        assert storage.deleted_keys == [
            accepted_key
        ]

        # Retry the SAME database job.
        retry_job = prepare_job_retry(
            database_session=database_session,
            job_id=job_id,
        )

        assert str(retry_job.job_id) == job_id
        assert retry_job.retry_count == 1

        locations = store_result_streams(
            storage_service=storage,
            job_id=job_id,
            accepted_output=io.BytesIO(
                b'{"record_index":1}\n'
            ),
            rejected_output=io.BytesIO(),
        )

        complete_job(
            database_session=database_session,
            job_id=job_id,
            total_records=1,
            accepted_count=1,
            rejected_count=0,
            accepted_output_location=(
                locations[
                    "accepted_output_location"
                ]
            ),
            rejected_output_location=(
                locations[
                    "rejected_output_location"
                ]
            ),
        )

        jobs = database_session.scalars(
            select(IngestionJob).where(
                IngestionJob.file_id
                == file_asset.id
            )
        ).all()

        # Retry did not create job #2.
        assert len(jobs) == 1

        final_job = jobs[0]

        assert str(final_job.job_id) == job_id
        assert final_job.status == "completed"
        assert final_job.retry_count == 1

        expected_keys = {
            (
                f"results/{job_id}/"
                "accepted.ndjson"
            ),
            (
                f"results/{job_id}/"
                "rejected.ndjson"
            ),
        }

        # Exactly one deterministic output pair.
        assert set(storage.objects) == expected_keys

        assert (
            final_job.accepted_output_location
            in expected_keys
        )

        assert (
            final_job.rejected_output_location
            in expected_keys
        )

    finally:
        database_session.close()
        cleanup_dataset(dataset_id)


def test_rewriting_same_job_outputs_does_not_duplicate_objects():
    storage = RetryStorage()

    job_id = str(uuid4())

    first_locations = store_result_streams(
        storage_service=storage,
        job_id=job_id,
        accepted_output=io.BytesIO(
            b'{"attempt":1}\n'
        ),
        rejected_output=io.BytesIO(),
    )

    first_keys = set(
        storage.objects
    )

    second_locations = store_result_streams(
        storage_service=storage,
        job_id=job_id,
        accepted_output=io.BytesIO(
            b'{"attempt":2}\n'
        ),
        rejected_output=io.BytesIO(),
    )

    # Same job ID means exactly the same
    # deterministic object references.
    assert second_locations == first_locations

    assert set(storage.objects) == first_keys

    assert len(storage.objects) == 2

    accepted_key = (
        f"results/{job_id}/accepted.ndjson"
    )

    # Same key was replaced, not duplicated.
    assert storage.objects[
        accepted_key
    ] == b'{"attempt":2}\n'
