import hashlib
from io import BytesIO

import pytest
from fastapi import UploadFile
from starlette.datastructures import Headers

from app.services.file_security import (
    FileSecurityError,
    calculate_sha256,
    decode_csv_content,
    sanitise_filename,
    validate_content_type,
    validate_csv_structure,
    validate_extension,
    validate_file_size,
    validate_uploaded_file,
)


@pytest.fixture
def anyio_backend():
    return "asyncio"


def make_upload_file(
    filename: str,
    content: bytes,
    content_type: str,
) -> UploadFile:
    return UploadFile(
        file=BytesIO(content),
        filename=filename,
        headers=Headers(
            {
                "content-type": content_type,
            }
        ),
    )


def test_valid_csv_extension():
    validate_extension("sample.csv")


def test_valid_uppercase_csv_extension():
    validate_extension("sample.CSV")


def test_valid_json_extension():
    validate_extension("sample.json")


def test_valid_uppercase_json_extension():
    validate_extension("sample.JSON")


def test_valid_ndjson_extension():
    validate_extension("sample.ndjson")


def test_valid_uppercase_ndjson_extension():
    validate_extension("sample.NDJSON")


def test_reject_exe_file():
    with pytest.raises(FileSecurityError) as exc:
        validate_extension("malware.exe")

    assert "UPLOAD-002" in str(exc.value)


def test_reject_python_file():
    with pytest.raises(FileSecurityError) as exc:
        validate_extension("script.py")

    assert "UPLOAD-002" in str(exc.value)


def test_reject_zip_file():
    with pytest.raises(FileSecurityError) as exc:
        validate_extension("archive.zip")

    assert "UPLOAD-002" in str(exc.value)


def test_reject_missing_filename():
    with pytest.raises(FileSecurityError) as exc:
        validate_extension("")

    assert "UPLOAD-001" in str(exc.value)


def test_valid_csv_content_type():
    validate_content_type("text/csv")


def test_valid_json_content_type():
    validate_content_type("application/json")


def test_valid_ndjson_content_type():
    validate_content_type(
        "application/x-ndjson"
    )


def test_valid_ndjson_alternative_content_type():
    validate_content_type(
        "application/ndjson"
    )


def test_valid_plain_text_content_type():
    validate_content_type("text/plain")


def test_reject_executable_content_type():
    with pytest.raises(FileSecurityError) as exc:
        validate_content_type(
            "application/x-msdownload"
        )

    assert "UPLOAD-003" in str(exc.value)


def test_reject_zip_content_type():
    with pytest.raises(FileSecurityError) as exc:
        validate_content_type(
            "application/zip"
        )

    assert "UPLOAD-003" in str(exc.value)


def test_sanitise_normal_filename():
    safe_name = sanitise_filename(
        "patient data.csv"
    )

    assert " " not in safe_name
    assert safe_name.endswith(
        "_patient_data.csv"
    )


def test_block_path_traversal():
    safe_name = sanitise_filename(
        "../../../etc/passwd.csv"
    )

    assert "../" not in safe_name
    assert "/" not in safe_name
    assert safe_name.endswith(
        "_passwd.csv"
    )


def test_block_windows_path_traversal():
    safe_name = sanitise_filename(
        "..\\..\\Windows\\system32\\dangerous.csv"
    )

    assert "\\" not in safe_name
    assert ".." not in safe_name
    assert safe_name.endswith(
        "_dangerous.csv"
    )


def test_valid_file_size():
    content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs1001,1,12345,0.05\n"
    )

    validate_file_size(content)


def test_reject_empty_file():
    with pytest.raises(
        FileSecurityError
    ) as exc:
        validate_file_size(b"")

    assert "UPLOAD-004" in str(exc.value)


def test_reject_large_file(monkeypatch):
    monkeypatch.setattr(
        "app.services.file_security.MAX_FILE_SIZE",
        10 * 1024 * 1024,
    )
    monkeypatch.setattr(
        "app.services.file_security.MAX_FILE_SIZE_MB",
        10,
    )
    content = (
        b"a"
        * (10 * 1024 * 1024 + 1)
    )

    with pytest.raises(
        FileSecurityError
    ) as exc:
        validate_file_size(content)

    assert "UPLOAD-005" in str(exc.value)


def test_valid_utf8_content():
    content = (
        b"variant_id,chromosome\n"
        b"rs1001,1\n"
    )

    decoded = decode_csv_content(
        content
    )

    assert "variant_id" in decoded


def test_reject_binary_file_renamed_csv():
    content = (
        b"MZ\x00\x00\x01\x02binary-program"
    )

    with pytest.raises(
        FileSecurityError
    ) as exc:
        decode_csv_content(content)

    assert "UPLOAD-006" in str(exc.value)


def test_reject_invalid_utf8():
    content = b"\xff\xfe\xfa\xfb"

    with pytest.raises(
        FileSecurityError
    ) as exc:
        decode_csv_content(content)

    assert "UPLOAD-007" in str(exc.value)


def test_valid_csv_structure():
    csv_text = (
        "variant_id,chromosome,position,p_value\n"
        "rs1001,1,12345,0.05\n"
    )

    validate_csv_structure(csv_text)


def test_reject_blank_header():
    csv_text = (
        ",,,\n"
        "rs1001,1,12345,0.05\n"
    )

    with pytest.raises(
        FileSecurityError
    ) as exc:
        validate_csv_structure(csv_text)

    assert "UPLOAD-008" in str(exc.value)


def test_sha256_checksum():
    content = b"scientific-data"

    expected = hashlib.sha256(
        content
    ).hexdigest()

    result = calculate_sha256(
        content
    )

    assert result == expected


def test_same_file_produces_same_checksum():
    content = (
        b"variant_id,chromosome\n"
        b"rs1001,1\n"
    )

    checksum_one = calculate_sha256(
        content
    )

    checksum_two = calculate_sha256(
        content
    )

    assert checksum_one == checksum_two


def test_different_files_produce_different_checksums():
    content_one = b"dataset-one"
    content_two = b"dataset-two"

    checksum_one = calculate_sha256(
        content_one
    )

    checksum_two = calculate_sha256(
        content_two
    )

    assert checksum_one != checksum_two


@pytest.mark.anyio
async def test_validate_csv_upload_returns_source_format():
    file = make_upload_file(
        filename="sample.csv",
        content=(
            b"variant_id,chromosome,position,p_value\n"
            b"rs1001,1,12345,0.05\n"
        ),
        content_type="text/csv",
    )

    result = await validate_uploaded_file(
        file
    )

    assert result["valid"] is True
    assert result["source_format"] == "csv"
    assert result["size_bytes"] > 0
    assert result["sha256"]


@pytest.mark.anyio
async def test_validate_json_upload_returns_source_format():
    file = make_upload_file(
        filename="sample.json",
        content=(
            b'[{"variant_id":"rs1001",'
            b'"chromosome":"1",'
            b'"position":12345,'
            b'"p_value":0.05}]'
        ),
        content_type="application/json",
    )

    result = await validate_uploaded_file(
        file
    )

    assert result["valid"] is True
    assert result["source_format"] == "json"


@pytest.mark.anyio
async def test_validate_ndjson_upload_returns_source_format():
    file = make_upload_file(
        filename="sample.ndjson",
        content=(
            b'{"variant_id":"rs1001"}\n'
            b'{"variant_id":"rs1002"}\n'
        ),
        content_type="application/x-ndjson",
    )

    result = await validate_uploaded_file(
        file
    )

    assert result["valid"] is True
    assert result["source_format"] == "ndjson"


@pytest.mark.anyio
async def test_malformed_ndjson_reaches_reader_layer():
    file = make_upload_file(
        filename="sample.ndjson",
        content=(
            b'{"variant_id":"rs1001"}\n'
            b'not-valid-json\n'
        ),
        content_type="application/x-ndjson",
    )

    result = await validate_uploaded_file(
        file
    )

    assert result["valid"] is True
    assert result["source_format"] == "ndjson"

@pytest.mark.parametrize("limit", [1024, 2048])
def test_configured_size_boundary(monkeypatch, limit):
    from app.services import file_security

    monkeypatch.setattr(file_security, "MAX_FILE_SIZE", limit)

    file_security.validate_file_size(b"x" * limit)

    with pytest.raises(FileSecurityError):
        file_security.validate_file_size(b"x" * (limit + 1))
