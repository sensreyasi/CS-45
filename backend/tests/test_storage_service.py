import hashlib
import io
from pathlib import Path

import pytest

import app.services.storage_service as storage_module
from app.services.storage_service import (
    LocalStorageService,
    StorageError,
    UploadTooLargeError,
    calculate_sha256_stream,
    detect_source_format,
    generate_result_storage_key,
    generate_storage_key,
)


class TrackingOutput(io.BytesIO):
    """Record the size of every downloaded chunk."""

    def __init__(self):
        super().__init__()
        self.write_sizes: list[int] = []

    def write(self, content: bytes) -> int:
        self.write_sizes.append(
            len(content)
        )
        return super().write(content)


def test_detect_csv_format():
    assert detect_source_format("dataset.csv") == "csv"


def test_detect_json_format():
    assert detect_source_format("dataset.json") == "json"


def test_detect_ndjson_format():
    assert detect_source_format("dataset.ndjson") == "ndjson"


def test_detect_uppercase_extension():
    assert detect_source_format("DATA.JSON") == "json"


def test_reject_unsupported_format():
    with pytest.raises(StorageError):
        detect_source_format("malware.exe")


def test_generate_csv_storage_key():
    key = generate_storage_key("csv")

    assert key.startswith("raw/")
    assert key.endswith(".csv")
    assert ".." not in key


def test_generate_json_storage_key():
    key = generate_storage_key("json")

    assert key.startswith("raw/")
    assert key.endswith(".json")


def test_generate_ndjson_storage_key():
    key = generate_storage_key("ndjson")

    assert key.startswith("raw/")
    assert key.endswith(".ndjson")

def test_generate_accepted_result_storage_key():
    job_id = (
        "123e4567-e89b-12d3-a456-426614174000"
    )

    key = generate_result_storage_key(
        job_id,
        "accepted",
    )

    assert key == (
        "results/"
        "123e4567-e89b-12d3-a456-426614174000/"
        "accepted.ndjson"
    )


def test_generate_rejected_result_storage_key():
    job_id = (
        "123e4567-e89b-12d3-a456-426614174000"
    )

    key = generate_result_storage_key(
        job_id,
        "rejected",
    )

    assert key.endswith(
        "/rejected.ndjson"
    )


@pytest.mark.parametrize(
    "result_type",
    [
        "",
        "raw",
        "successful",
        "errors",
    ],
)
def test_reject_invalid_result_storage_type(
    result_type,
):
    with pytest.raises(
        StorageError,
        match=(
            "Result type must be accepted "
            "or rejected"
        ),
    ):
        generate_result_storage_key(
            (
                "123e4567-e89b-12d3-"
                "a456-426614174000"
            ),
            result_type,
        )


def test_reject_invalid_result_job_id():
    with pytest.raises(
        StorageError,
        match="job_id must be a valid UUID",
    ):
        generate_result_storage_key(
            "not-a-uuid",
            "accepted",
        )

def test_storage_keys_are_unique():
    key_one = generate_storage_key("json")
    key_two = generate_storage_key("json")

    assert key_one != key_two


def test_reject_invalid_storage_format():
    with pytest.raises(StorageError):
        generate_storage_key("exe")


def test_sha256_stream_matches_bytes():
    content = b'{"variant_id": "rs123"}'

    stream = io.BytesIO(content)

    checksum, size = calculate_sha256_stream(stream)

    expected = hashlib.sha256(content).hexdigest()

    assert checksum == expected
    assert size == len(content)


def test_sha256_resets_stream_position():
    stream = io.BytesIO(b"example-data")

    calculate_sha256_stream(stream)

    assert stream.tell() == 0


def test_empty_stream_rejected():
    stream = io.BytesIO(b"")

    with pytest.raises(StorageError):
        calculate_sha256_stream(stream)


def test_oversized_stream_rejected(monkeypatch):
    monkeypatch.setattr(
        storage_module,
        "MAX_UPLOAD_SIZE_BYTES",
        5,
    )

    monkeypatch.setattr(
        storage_module,
        "MAX_UPLOAD_SIZE_MB",
        1,
    )

    stream = io.BytesIO(b"123456")

    with pytest.raises(UploadTooLargeError):
        calculate_sha256_stream(
            stream,
            chunk_size=2,
        )


def test_store_stream(tmp_path):
    service = LocalStorageService(tmp_path)

    content = b'{"name": "scientific-data"}'

    stream = io.BytesIO(content)

    storage_key = "raw/test-file.json"

    returned_reference = service.store_stream(
        stream,
        storage_key,
    )

    stored_file = (
        Path(tmp_path) / storage_key
    )

    assert returned_reference == storage_key
    assert stored_file.exists()
    assert stored_file.read_bytes() == content


def test_storage_does_not_return_host_path(tmp_path):
    service = LocalStorageService(tmp_path)

    stream = io.BytesIO(b'{"test": true}')

    storage_key = "raw/safe.json"

    returned_reference = service.store_stream(
        stream,
        storage_key,
    )

    assert returned_reference == storage_key
    assert str(tmp_path) not in returned_reference


def test_reject_path_traversal_storage_key(tmp_path):
    service = LocalStorageService(tmp_path)

    stream = io.BytesIO(b"unsafe")

    with pytest.raises(StorageError):
        service.store_stream(
            stream,
            "../../../unsafe.json",
        )

def test_download_to_stream_uses_bounded_chunks(
    tmp_path,
):
    service = LocalStorageService(
        tmp_path
    )

    content = b"bounded-local-download"

    service.store_stream(
        io.BytesIO(content),
        "raw/download.json",
    )

    output = TrackingOutput()

    service.download_to_stream(
        "raw/download.json",
        output,
        chunk_size=4,
    )

    assert output.getvalue() == content
    assert output.write_sizes
    assert all(
        write_size <= 4
        for write_size in output.write_sizes
    )
    assert output.tell() == 0


def test_download_rejects_path_traversal(
    tmp_path,
):
    service = LocalStorageService(
        tmp_path
    )

    with pytest.raises(
        StorageError,
        match="Unsafe storage key",
    ):
        service.download_to_stream(
            "../../../unsafe.json",
            io.BytesIO(),
        )


def test_download_rejects_missing_object(
    tmp_path,
):
    service = LocalStorageService(
        tmp_path
    )

    with pytest.raises(
        StorageError,
        match="does not exist",
    ):
        service.download_to_stream(
            "raw/missing.json",
            io.BytesIO(),
        )


def test_download_rejects_invalid_chunk_size(
    tmp_path,
):
    service = LocalStorageService(
        tmp_path
    )

    with pytest.raises(
        StorageError,
        match="chunk size must be positive",
    ):
        service.download_to_stream(
            "raw/file.json",
            io.BytesIO(),
            chunk_size=0,
        )


def test_detect_tsv_format():
    assert detect_source_format("dataset.tsv") == "tsv"


def test_generate_tsv_storage_key():
    key = generate_storage_key("tsv")

    assert key.startswith("raw/")
    assert key.endswith(".tsv")


def test_detect_json_zst_format():
    assert (
        detect_source_format("dataset.json.zst")
        == "json_zst"
    )


def test_detect_uppercase_json_zst_format():
    assert (
        detect_source_format("DATA.JSON.ZST")
        == "json_zst"
    )


def test_generate_json_zst_storage_key():
    key = generate_storage_key(
        "json_zst"
    )

    assert key.startswith("raw/")
    assert key.endswith(".json.zst")
    assert ".." not in key
