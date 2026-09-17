import asyncio
import io

import pytest
from fastapi import UploadFile
from starlette.datastructures import Headers

from app.services.file_security import (
    FileSecurityError,
    validate_content_type,
    validate_uploaded_file,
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


def test_ndjson_octet_stream_is_allowed():
    content = (
        b'{"variant_id":"rs1"}\n'
        b'{"variant_id":"rs2"}\n'
    )

    upload = make_upload(
        "variants.ndjson",
        content,
        "application/octet-stream",
    )

    result = asyncio.run(
        validate_uploaded_file(upload)
    )

    assert result["valid"] is True
    assert result["source_format"] == "ndjson"
    assert (
        result["content_type"]
        == "application/octet-stream"
    )

    assert upload.file.tell() == 0


def test_octet_stream_is_not_allowed_for_csv():
    with pytest.raises(
        FileSecurityError,
        match="UPLOAD-003",
    ):
        validate_content_type(
            "application/octet-stream",
            "variants.csv",
        )


def test_binary_ndjson_octet_stream_is_rejected():
    upload = make_upload(
        "variants.ndjson",
        b'{"variant_id":"rs1"}\x00binary',
        "application/octet-stream",
    )

    with pytest.raises(
        FileSecurityError,
        match="UPLOAD-006",
    ):
        asyncio.run(
            validate_uploaded_file(upload)
        )


def test_invalid_utf8_ndjson_octet_stream_is_rejected():
    upload = make_upload(
        "variants.ndjson",
        b'{"variant_id":"rs1"}\n\xff\xfe',
        "application/octet-stream",
    )

    with pytest.raises(
        FileSecurityError,
        match="UPLOAD-007",
    ):
        asyncio.run(
            validate_uploaded_file(upload)
        )
