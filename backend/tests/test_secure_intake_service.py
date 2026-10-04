import asyncio
import hashlib
import io
from pathlib import Path

import pytest
from fastapi import UploadFile
from starlette.datastructures import Headers

from app.services.file_security import FileSecurityError
from app.services.secure_intake_service import (
    store_secure_raw_upload,
)
from app.services.storage_service import (
    LocalStorageService,
)


def make_upload(
    filename: str,
    content: bytes,
    content_type: str,
) -> UploadFile:
    return UploadFile(
        filename=filename,
        file=io.BytesIO(content),
        headers=Headers(
            {
                "content-type": content_type,
            }
        ),
    )


def test_store_json_upload(tmp_path):
    content = b'{"variant_id":"rs123"}'

    upload = make_upload(
        "variants.json",
        content,
        "application/json",
    )

    service = LocalStorageService(tmp_path)

    result = asyncio.run(
        store_secure_raw_upload(
            upload,
            service,
        )
    )

    assert result["original_filename"] == "variants.json"
    assert result["source_format"] == "json"
    assert result["size_bytes"] == len(content)

    assert result["sha256"] == hashlib.sha256(
        content
    ).hexdigest()

    assert result["storage_key"].startswith("raw/")
    assert result["storage_key"].endswith(".json")

    stored_file = (
        Path(tmp_path)
        / result["storage_key"]
    )

    assert stored_file.exists()
    assert stored_file.read_bytes() == content


def test_store_ndjson_upload(tmp_path):
    content = (
        b'{"variant_id":"rs1"}\n'
        b'{"variant_id":"rs2"}\n'
    )

    upload = make_upload(
        "variants.ndjson",
        content,
        "application/x-ndjson",
    )

    service = LocalStorageService(tmp_path)

    result = asyncio.run(
        store_secure_raw_upload(
            upload,
            service,
        )
    )

    assert result["source_format"] == "ndjson"
    assert result["storage_key"].endswith(".ndjson")


def test_store_csv_upload(tmp_path):
    content = (
        b"variant_id,position\n"
        b"rs123,123\n"
    )

    upload = make_upload(
        "variants.csv",
        content,
        "text/csv",
    )

    service = LocalStorageService(tmp_path)

    result = asyncio.run(
        store_secure_raw_upload(
            upload,
            service,
        )
    )

    assert result["source_format"] == "csv"
    assert result["storage_key"].endswith(".csv")


def test_original_filename_does_not_control_storage_key(
    tmp_path,
):
    content = b'{"test":true}'

    upload = make_upload(
        "../../../danger.json",
        content,
        "application/json",
    )

    service = LocalStorageService(tmp_path)

    result = asyncio.run(
        store_secure_raw_upload(
            upload,
            service,
        )
    )

    assert "../" not in result["storage_key"]
    assert result["storage_key"].startswith("raw/")


def test_storage_reference_does_not_leak_host_path(
    tmp_path,
):
    upload = make_upload(
        "data.json",
        b'{"test":true}',
        "application/json",
    )

    service = LocalStorageService(tmp_path)

    result = asyncio.run(
        store_secure_raw_upload(
            upload,
            service,
        )
    )

    assert str(tmp_path) not in result[
        "storage_reference"
    ]


def test_file_pointer_is_reset(tmp_path):
    upload = make_upload(
        "data.json",
        b'{"test":true}',
        "application/json",
    )

    service = LocalStorageService(tmp_path)

    asyncio.run(
        store_secure_raw_upload(
            upload,
            service,
        )
    )

    assert upload.file.tell() == 0


def test_reject_unsupported_extension(tmp_path):
    upload = make_upload(
        "malware.exe",
        b"danger",
        "application/octet-stream",
    )

    service = LocalStorageService(tmp_path)

    with pytest.raises(
        FileSecurityError,
        match="UPLOAD-002",
    ):
        asyncio.run(
            store_secure_raw_upload(
                upload,
                service,
            )
        )


def test_reject_mismatched_content_type(tmp_path):
    upload = make_upload(
        "data.csv",
        b"a,b\n1,2\n",
        "application/json",
    )

    service = LocalStorageService(tmp_path)

    with pytest.raises(
        FileSecurityError,
        match="UPLOAD-003",
    ):
        asyncio.run(
            store_secure_raw_upload(
                upload,
                service,
            )
        )


def test_store_tsv_upload(tmp_path):
    content = (
        b"variant_id\tposition\n"
        b"rs123\t123\n"
    )

    upload = make_upload(
        "variants.tsv",
        content,
        "text/tab-separated-values",
    )

    service = LocalStorageService(tmp_path)

    result = asyncio.run(
        store_secure_raw_upload(
            upload,
            service,
        )
    )

    assert result["source_format"] == "tsv"
    assert result["storage_key"].endswith(".tsv")
    assert result["size_bytes"] == len(content)
