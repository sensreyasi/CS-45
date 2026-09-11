import pytest

from app.services.json_ndjson_parser import (
    StructuredParseError,
    parse_json,
    parse_ndjson,
    process_json,
    process_ndjson,
)


def test_parse_single_json_object():
    content = (
        b'{"variant_id":"rs1001",'
        b'"chromosome":"1",'
        b'"position":12345,'
        b'"p_value":0.05}'
    )

    result = parse_json(
        content=content,
        filename="single.json",
    )

    assert result["metadata"]["source_format"] == "json"
    assert result["metadata"]["record_count"] == 1
    assert result["records"][0]["row_number"] == 1
    assert (
        result["records"][0]["record"]["position"]
        == 12345
    )


def test_parse_json_array_preserves_identity():
    content = b"""[
        {"variant_id": "rs1"},
        {"variant_id": "rs2"},
        {"variant_id": "rs3"}
    ]"""

    result = parse_json(
        content=content,
        filename="records.json",
    )

    assert len(result["records"]) == 3

    assert [
        item["row_number"]
        for item in result["records"]
    ] == [1, 2, 3]


def test_json_preserves_native_values():
    content = b"""{
        "variant_id": "rs1001",
        "position": 12345,
        "p_value": 0.05,
        "active": true,
        "note": null
    }"""

    result = process_json(
        content=content,
        filename="native.json",
    )

    record = (
        result["accepted_records"][0]["record"]
    )

    assert record["position"] == 12345
    assert isinstance(record["position"], int)

    assert record["p_value"] == 0.05
    assert isinstance(record["p_value"], float)

    assert record["active"] is True
    assert record["note"] is None


def test_reject_malformed_json():
    with pytest.raises(
        StructuredParseError,
        match="Invalid JSON",
    ):
        parse_json(
            content=b'{"variant_id":',
            filename="bad.json",
        )


def test_reject_json_scalar():
    with pytest.raises(
        StructuredParseError,
        match="object or an array of objects",
    ):
        parse_json(
            content=b'"not-an-object"',
            filename="scalar.json",
        )


def test_parse_ndjson_records():
    content = (
        b'{"variant_id":"rs1","position":10}\n'
        b'{"variant_id":"rs2","position":20}\n'
    )

    result = parse_ndjson(
        content=content,
        filename="records.ndjson",
    )

    assert result["metadata"]["source_format"] == "ndjson"
    assert result["metadata"]["record_count"] == 2

    assert [
        item["row_number"]
        for item in result["records"]
    ] == [1, 2]


def test_ndjson_blank_lines_preserve_source_line_numbers():
    content = (
        b'{"variant_id":"rs1"}\n'
        b'\n'
        b'{"variant_id":"rs2"}\n'
    )

    result = parse_ndjson(
        content=content,
        filename="blank-lines.ndjson",
    )

    assert len(result["records"]) == 2

    assert [
        item["row_number"]
        for item in result["records"]
    ] == [1, 3]


def test_reject_malformed_ndjson_with_line_number():
    content = (
        b'{"variant_id":"rs1"}\n'
        b'{"variant_id":\n'
    )

    with pytest.raises(
        StructuredParseError,
        match="line 2",
    ):
        parse_ndjson(
            content=content,
            filename="bad.ndjson",
        )


def test_reject_ndjson_non_object_record():
    content = (
        b'{"variant_id":"rs1"}\n'
        b'123\n'
    )

    with pytest.raises(
        StructuredParseError,
        match="line 2",
    ):
        parse_ndjson(
            content=content,
            filename="scalar.ndjson",
        )


def test_ndjson_preserves_all_validation_errors():
    def validator(record):
        return [
            "position must be integer",
            "p_value must be between 0 and 1",
        ]

    content = (
        b'{"variant_id":"rs1",'
        b'"position":"bad",'
        b'"p_value":2.5}\n'
    )

    result = process_ndjson(
        content=content,
        filename="rejected.ndjson",
        validator=validator,
    )

    assert result["accepted_count"] == 0
    assert result["rejected_count"] == 1

    rejected = result["rejected_records"][0]

    assert rejected["row_number"] == 1

    assert rejected["errors"] == [
        "position must be integer",
        "p_value must be between 0 and 1",
    ]

    # Original native value is preserved.
    assert rejected["record"]["p_value"] == 2.5
    assert isinstance(
        rejected["record"]["p_value"],
        float,
    )
