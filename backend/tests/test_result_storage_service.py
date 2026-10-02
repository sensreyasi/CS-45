import io
import json

import pytest

from app.services.result_storage_service import (
    append_result_batch,
    store_result_streams,
)
from app.services.storage_service import (
    StorageError,
)

JOB_ID = (
    "123e4567-e89b-12d3-a456-426614174000"
)


class FakeStorageService:
    def __init__(
        self,
        fail_on_suffix: str | None = None,
    ):
        self.objects: dict[str, bytes] = {}
        self.deleted_keys: list[str] = []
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

        self.objects[storage_key] = (
            stream.read()
        )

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


def test_append_result_batch_writes_ndjson():
    accepted_output = io.BytesIO()
    rejected_output = io.BytesIO()

    accepted_record = {
        "record_index": 1,
        "source_line": 2,
        "record_data": {
            "variant_id": "rs-accepted",
        },
    }

    rejected_record = {
        "record_index": 2,
        "source_line": 3,
        "record_data": {
            "variant_id": "rs-rejected",
        },
        "errors": [
            {
                "field_path": "position",
                "reason_code": "INVALID_INTEGER",
                "message": (
                    "position must be integer"
                ),
            }
        ],
    }

    append_result_batch(
        accepted_output=accepted_output,
        rejected_output=rejected_output,
        accepted_records=[
            accepted_record
        ],
        rejected_records=[
            rejected_record
        ],
    )

    accepted_lines = (
        accepted_output.getvalue()
        .decode("utf-8")
        .splitlines()
    )

    rejected_lines = (
        rejected_output.getvalue()
        .decode("utf-8")
        .splitlines()
    )

    assert len(accepted_lines) == 1
    assert len(rejected_lines) == 1

    assert json.loads(
        accepted_lines[0]
    ) == accepted_record

    assert json.loads(
        rejected_lines[0]
    ) == rejected_record


def test_store_result_streams_stores_both_outputs():
    storage = FakeStorageService()

    accepted_output = io.BytesIO(
        b'{"record_index":1}\n'
    )

    rejected_output = io.BytesIO(
        b'{"record_index":2}\n'
    )

    locations = store_result_streams(
        storage_service=storage,
        job_id=JOB_ID,
        accepted_output=accepted_output,
        rejected_output=rejected_output,
    )

    accepted_key = (
        f"results/{JOB_ID}/accepted.ndjson"
    )

    rejected_key = (
        f"results/{JOB_ID}/rejected.ndjson"
    )

    assert locations == {
        "accepted_output_location": (
            accepted_key
        ),
        "rejected_output_location": (
            rejected_key
        ),
    }

    assert storage.objects[
        accepted_key
    ] == b'{"record_index":1}\n'

    assert storage.objects[
        rejected_key
    ] == b'{"record_index":2}\n'

    assert accepted_output.tell() == 0
    assert rejected_output.tell() == 0


def test_result_upload_failure_removes_orphan():
    storage = FakeStorageService(
        fail_on_suffix="rejected.ndjson"
    )

    accepted_output = io.BytesIO(
        b'{"record_index":1}\n'
    )

    rejected_output = io.BytesIO(
        b'{"record_index":2}\n'
    )

    with pytest.raises(
        StorageError,
        match="forced result upload failure",
    ):
        store_result_streams(
            storage_service=storage,
            job_id=JOB_ID,
            accepted_output=accepted_output,
            rejected_output=rejected_output,
        )

    accepted_key = (
        f"results/{JOB_ID}/accepted.ndjson"
    )

    assert storage.objects == {}

    assert storage.deleted_keys == [
        accepted_key
    ]

    assert accepted_output.tell() == 0
    assert rejected_output.tell() == 0


def test_empty_result_streams_are_stored():
    storage = FakeStorageService()

    locations = store_result_streams(
        storage_service=storage,
        job_id=JOB_ID,
        accepted_output=io.BytesIO(),
        rejected_output=io.BytesIO(),
    )

    assert set(
        storage.objects
    ) == {
        locations[
            "accepted_output_location"
        ],
        locations[
            "rejected_output_location"
        ],
    }

    assert all(
        content == b""
        for content in storage.objects.values()
    )


def test_non_json_result_is_rejected():
    with pytest.raises(
        ValueError,
        match="must be JSON serializable",
    ):
        append_result_batch(
            accepted_output=io.BytesIO(),
            rejected_output=io.BytesIO(),
            accepted_records=[
                {
                    "record_data": {
                        "invalid": object(),
                    }
                }
            ],
            rejected_records=[],
        )


def test_different_jobs_use_isolated_result_locations():
    storage = FakeStorageService()

    first_job_id = (
        "123e4567-e89b-12d3-a456-426614174001"
    )
    second_job_id = (
        "123e4567-e89b-12d3-a456-426614174002"
    )

    first_locations = store_result_streams(
        storage_service=storage,
        job_id=first_job_id,
        accepted_output=io.BytesIO(
            b'{"config":"A","accepted":true}\n'
        ),
        rejected_output=io.BytesIO(
            b'{"config":"A","rejected":true}\n'
        ),
    )

    second_locations = store_result_streams(
        storage_service=storage,
        job_id=second_job_id,
        accepted_output=io.BytesIO(
            b'{"config":"B","accepted":true}\n'
        ),
        rejected_output=io.BytesIO(
            b'{"config":"B","rejected":true}\n'
        ),
    )

    assert (
        first_locations["accepted_output_location"]
        != second_locations["accepted_output_location"]
    )
    assert (
        first_locations["rejected_output_location"]
        != second_locations["rejected_output_location"]
    )

    assert set(storage.objects) == {
        f"results/{first_job_id}/accepted.ndjson",
        f"results/{first_job_id}/rejected.ndjson",
        f"results/{second_job_id}/accepted.ndjson",
        f"results/{second_job_id}/rejected.ndjson",
    }

    assert storage.objects[
        f"results/{first_job_id}/accepted.ndjson"
    ] == b'{"config":"A","accepted":true}\n'

    assert storage.objects[
        f"results/{second_job_id}/accepted.ndjson"
    ] == b'{"config":"B","accepted":true}\n'


def test_retry_same_job_uses_deterministic_result_locations():
    storage = FakeStorageService()

    job_id = (
        "123e4567-e89b-12d3-a456-426614174003"
    )

    first_locations = store_result_streams(
        storage_service=storage,
        job_id=job_id,
        accepted_output=io.BytesIO(
            b'{"attempt":1}\n'
        ),
        rejected_output=io.BytesIO(),
    )

    retry_locations = store_result_streams(
        storage_service=storage,
        job_id=job_id,
        accepted_output=io.BytesIO(
            b'{"attempt":2}\n'
        ),
        rejected_output=io.BytesIO(),
    )

    assert retry_locations == first_locations

    assert set(storage.objects) == {
        f"results/{job_id}/accepted.ndjson",
        f"results/{job_id}/rejected.ndjson",
    }

    assert storage.objects[
        f"results/{job_id}/accepted.ndjson"
    ] == b'{"attempt":2}\n'
