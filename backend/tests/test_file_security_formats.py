import pytest

import app.services.file_security as file_security
from app.services.file_security import (
    FileSecurityError,
    detect_source_format,
    validate_content_type,
    validate_extension,
    validate_json_structure,
    validate_ndjson_structure,
)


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
