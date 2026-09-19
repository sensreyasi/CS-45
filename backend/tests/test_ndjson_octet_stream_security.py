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


def make_upload(filename, content):
    return UploadFile(
        filename=filename,
        file=io.BytesIO(content),
        headers=Headers({
            "content-type": "application/octet-stream",
        }),
    )


@pytest.mark.parametrize("filename", ["dataset.ndjson", "DATA.NDJSON"])
def test_valid_ndjson_octet_stream_upload(filename):
    upload = make_upload(
        filename,
        b'{"variant_id":"rs1"}' + bytes([10]),
    )

    result = asyncio.run(validate_uploaded_file(upload))

    assert result["valid"] is True
    assert result["source_format"] == "ndjson"


@pytest.mark.parametrize("filename", ["dataset.csv", "dataset.json"])
def test_octet_stream_is_not_allowed_for_other_formats(filename):
    with pytest.raises(FileSecurityError, match="UPLOAD-003"):
        validate_content_type("application/octet-stream", filename)


@pytest.mark.parametrize(
    "content, error_code",
    [
        (b'{"variant_id":"rs1"}' + bytes([0]) + b"binary", "UPLOAD-006"),
        (b'{"variant_id":"rs1"}' + bytes([10, 255]), "UPLOAD-007"),
    ],
)
def test_binary_or_invalid_utf8_ndjson_is_rejected(content, error_code):
    upload = make_upload("dataset.ndjson", content)

    with pytest.raises(FileSecurityError, match=error_code):
        asyncio.run(validate_uploaded_file(upload))


def test_octet_stream_does_not_bypass_extension_check():
    upload = make_upload(
        "dataset.exe",
        b'{"variant_id":"rs1"}' + bytes([10]),
    )

    with pytest.raises(FileSecurityError, match="UPLOAD-002"):
        asyncio.run(validate_uploaded_file(upload))
