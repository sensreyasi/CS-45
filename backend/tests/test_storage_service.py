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
    generate_storage_key,
)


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
