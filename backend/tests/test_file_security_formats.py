import asyncio
import io

import pytest
from fastapi import UploadFile
from starlette.datastructures import Headers

from app.services import file_security
from app.services.file_security import (
    FileSecurityError,
    detect_source_format,
    validate_content_type,
    validate_extension,
    validate_json_structure,
    validate_ndjson_structure,
)


class TrackingStream(io.BytesIO):
    """Record every requested read size."""

    def __init__(self, content: bytes):
        super().__init__(content)
        self.read_sizes: list[int] = []

    def read(self, size: int = -1) -> bytes:
        self.read_sizes.append(size)
        return super().read(size)


def test_accept_json_extension():
    validate_extension("dataset.json")


def test_accept_ndjson_extension():
    validate_extension("dataset.ndjson")


def test_detect_json_source_format():
    assert detect_source_format("dataset.json") == "json"


def test_detect_ndjson_source_format():
    assert detect_source_format("dataset.ndjson") == "ndjson"


def test_accept_json_content_type():
    validate_content_type(
        "application/json",
        "dataset.json",
    )


def test_accept_ndjson_content_type():
    validate_content_type(
        "application/x-ndjson",
        "dataset.ndjson",
    )


def test_accept_ndjson_octet_stream_fallback():
    validate_content_type(
        "application/octet-stream",
        "dataset.ndjson",
    )


def test_reject_octet_stream_for_csv():
    with pytest.raises(
        FileSecurityError,
        match="UPLOAD-003",
    ):
        validate_content_type(
            "application/octet-stream",
            "dataset.csv",
        )


def test_reject_mismatched_content_type():
    with pytest.raises(
        FileSecurityError,
        match="UPLOAD-003",
    ):
        validate_content_type(
            "application/json",
            "dataset.csv",
        )


def test_valid_json_object():
    validate_json_structure(
        '{"variant_id":"rs123","position":123}'
    )


def test_valid_json_array():
    validate_json_structure(
        '[{"variant_id":"rs1"},{"variant_id":"rs2"}]'
    )


def test_reject_malformed_json():
    with pytest.raises(
        FileSecurityError,
        match="UPLOAD-011",
    ):
        validate_json_structure(
            '{"variant_id":'
        )


def test_reject_json_scalar():
    with pytest.raises(
        FileSecurityError,
        match="UPLOAD-011",
    ):
        validate_json_structure(
            '"just-a-string"'
        )


def test_valid_ndjson():
    text = (
        '{"variant_id":"rs1"}\n'
        '{"variant_id":"rs2"}\n'
    )

    validate_ndjson_structure(text)


def test_ndjson_allows_blank_lines():
    text = (
        '{"variant_id":"rs1"}\n'
        '\n'
        '{"variant_id":"rs2"}\n'
    )

    validate_ndjson_structure(text)


def test_reject_invalid_ndjson_line():
    text = (
        '{"variant_id":"rs1"}\n'
        '{"variant_id":}\n'
    )

    with pytest.raises(
        FileSecurityError,
        match="UPLOAD-012",
    ):
        validate_ndjson_structure(text)


def test_reject_empty_ndjson():
    with pytest.raises(
        FileSecurityError,
        match="UPLOAD-004",
    ):
        validate_ndjson_structure(
            "\n\n   \n"
        )


def test_reject_oversized_json_record(
    monkeypatch,
):
    monkeypatch.setattr(
        file_security,
        "MAX_RECORD_SIZE_BYTES",
        5,
    )

    with pytest.raises(
        FileSecurityError,
        match="UPLOAD-010",
    ):
        validate_json_structure(
            '{"large":"record"}'
        )


def test_reject_oversized_ndjson_record(
    monkeypatch,
):
    monkeypatch.setattr(
        file_security,
        "MAX_RECORD_SIZE_BYTES",
        5,
    )

    with pytest.raises(
        FileSecurityError,
        match="UPLOAD-010",
    ):
        validate_ndjson_structure(
            '{"large":"record"}\n'
        )

def test_uploaded_file_validation_uses_bounded_reads(
    monkeypatch,
):
    content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs-bounded,1,100,0.05\n"
    )

    stream = TrackingStream(
        content
    )

    upload = UploadFile(
        filename="bounded.csv",
        file=stream,
        headers=Headers(
            {
                "content-type": "text/csv",
            }
        ),
    )

    monkeypatch.setattr(
        file_security,
        "UPLOAD_VALIDATION_CHUNK_SIZE",
        8,
    )

    result = asyncio.run(
        file_security.validate_uploaded_file(
            upload
        )
    )

    assert result["size_bytes"] == len(content)
    assert result["source_format"] == "csv"

    assert stream.read_sizes
    assert -1 not in stream.read_sizes

    assert all(
        read_size == 8
        for read_size in stream.read_sizes
    )

    assert stream.tell() == 0



def test_ndjson_octet_stream_fallback_validates_content():
    content = (
        b'{"variant_id":"rs1"}\n'
        b'{"variant_id":"rs2"}\n'
    )

    upload = UploadFile(
        filename="fallback.ndjson",
        file=io.BytesIO(content),
        headers=Headers(
            {
                "content-type": (
                    "application/octet-stream"
                ),
            }
        ),
    )

    result = asyncio.run(
        file_security.validate_uploaded_file(
            upload
        )
    )

    assert result["source_format"] == "ndjson"
    assert result["size_bytes"] == len(content)
    assert upload.file.tell() == 0


def test_ndjson_octet_stream_rejects_malformed_content():
    content = (
        b'{"variant_id":"rs1"}\n'
        b'{"variant_id":}\n'
    )

    upload = UploadFile(
        filename="fallback.ndjson",
        file=io.BytesIO(content),
        headers=Headers(
            {
                "content-type": (
                    "application/octet-stream"
                ),
            }
        ),
    )

    with pytest.raises(
        FileSecurityError,
        match="UPLOAD-012",
    ):
        asyncio.run(
            file_security.validate_uploaded_file(
                upload
            )
        )

    assert upload.file.tell() == 0


def test_ndjson_octet_stream_rejects_non_object_record():
    upload = UploadFile(
        filename="fallback.ndjson",
        file=io.BytesIO(b'"not-an-object"\n'),
        headers=Headers(
            {
                "content-type": (
                    "application/octet-stream"
                ),
            }
        ),
    )

    with pytest.raises(
        FileSecurityError,
        match="JSON object",
    ):
        asyncio.run(
            file_security.validate_uploaded_file(
                upload
            )
        )

    assert upload.file.tell() == 0


def test_accept_tsv_extension():
    validate_extension("dataset.tsv")


def test_detect_tsv_source_format():
    assert detect_source_format("dataset.tsv") == "tsv"


@pytest.mark.parametrize(
    "content_type",
    [
        "text/tab-separated-values",
        "text/tsv",
        "text/plain",
    ],
)
def test_accept_tsv_content_type(content_type):
    validate_content_type(
        content_type,
        "dataset.tsv",
    )


def test_reject_octet_stream_for_tsv():
    with pytest.raises(
        FileSecurityError,
        match="UPLOAD-003",
    ):
        validate_content_type(
            "application/octet-stream",
            "dataset.tsv",
        )


def test_accept_json_zst_extension():
    validate_extension("dataset.json.zst")


def test_accept_uppercase_json_zst_extension():
    validate_extension("DATASET.JSON.ZST")


def test_detect_json_zst_source_format():
    assert (
        detect_source_format("dataset.json.zst")
        == "json_zst"
    )


@pytest.mark.parametrize(
    "content_type",
    [
        "application/zstd",
        "application/x-zstd",
        "application/octet-stream",
    ],
)
def test_accept_json_zst_content_type(
    content_type,
):
    validate_content_type(
        content_type,
        "dataset.json.zst",
    )


def test_reject_json_content_type_for_json_zst():
    with pytest.raises(
        FileSecurityError,
        match="UPLOAD-003",
    ):
        validate_content_type(
            "application/json",
            "dataset.json.zst",
        )


def test_validate_json_zst_binary_upload():
    import zstandard

    payload = b'[{"sample_id":"ANK-001","value":42}]'

    compressed = (
        zstandard.ZstdCompressor().compress(
            payload
        )
    )

    upload = UploadFile(
        filename="dataset.json.zst",
        file=io.BytesIO(compressed),
        headers=Headers(
            {
                "content-type": (
                    "application/zstd"
                )
            }
        ),
    )

    result = asyncio.run(
        file_security.validate_uploaded_file(
            upload
        )
    )

    assert result["valid"] is True
    assert (
        result["source_format"]
        == "json_zst"
    )
    assert result["size_bytes"] == len(
        compressed
    )
    assert upload.file.tell() == 0
