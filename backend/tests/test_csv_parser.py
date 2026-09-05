from pathlib import Path

import pytest

from app.services.csv_parser import (
    CSVParseError,
    parse_csv,
    process_csv
)


SAMPLE_DATA_DIRECTORY = (
    Path(__file__).parent / "sample_data"
)


def read_sample(filename: str) -> bytes:
    sample_path = SAMPLE_DATA_DIRECTORY / filename
    return sample_path.read_bytes()


def validate_sample_record(
    record: dict[str, str]
) -> list[str]:
    """
    Temporary validator for parser testing.

    The QA team's validator will replace this function
    during the final integration.
    """

    errors: list[str] = []

    if not record.get("variant_id", "").strip():
        errors.append("variant_id is required")

    position_value = record.get("position", "")

    try:
        position = int(position_value)

        if position <= 0:
            errors.append(
                "position must be a positive integer"
            )
    except ValueError:
        errors.append(
            "position must be a positive integer"
        )

    p_value_text = record.get("p_value", "")

    try:
        p_value = float(p_value_text)

        if not 0 <= p_value <= 1:
            errors.append(
                "p_value must be between 0 and 1"
            )
    except ValueError:
        errors.append(
            "p_value must be between 0 and 1"
        )

    return errors


def test_parse_valid_csv_metadata():
    content = read_sample("valid_sample.csv")

    result = parse_csv(
        content=content,
        filename="valid_sample.csv"
    )

    metadata = result["metadata"]

    assert metadata["filename"] == "valid_sample.csv"
    assert metadata["file_size"] == len(content)
    assert metadata["column_count"] == 4
    assert metadata["columns"] == [
        "variant_id",
        "chromosome",
        "position",
        "p_value"
    ]
    assert metadata["record_count"] == 3
    assert len(result["records"]) == 3
    assert result["records"][0]["row_number"] == 2


def test_process_valid_csv():
    result = process_csv(
        content=read_sample("valid_sample.csv"),
        filename="valid_sample.csv",
        validator=validate_sample_record
    )

    assert result["total_records"] == 3
    assert result["accepted_count"] == 3
    assert result["rejected_count"] == 0


def test_process_mixed_csv():
    result = process_csv(
        content=read_sample("mixed_sample.csv"),
        filename="mixed_sample.csv",
        validator=validate_sample_record
    )

    assert result["total_records"] == 8
    assert result["accepted_count"] == 4
    assert result["rejected_count"] == 4

    rejected_rows = [
        item["row_number"]
        for item in result["rejected_records"]
    ]

    assert rejected_rows == [6, 7, 8, 9]

    assert result["rejected_records"][0]["errors"] == [
        "position must be a positive integer"
    ]


def test_process_invalid_csv():
    result = process_csv(
        content=read_sample("invalid_sample.csv"),
        filename="invalid_sample.csv",
        validator=validate_sample_record
    )

    assert result["total_records"] == 4
    assert result["accepted_count"] == 0
    assert result["rejected_count"] == 4


def test_reject_empty_csv():
    with pytest.raises(
        CSVParseError,
        match="CSV file is empty"
    ):
        parse_csv(
            content=b"",
            filename="empty.csv"
        )


def test_reject_invalid_encoding():
    with pytest.raises(
        CSVParseError,
        match="CSV file is not valid UTF-8"
    ):
        parse_csv(
            content=b"\xff\xfe\x00\x00",
            filename="invalid_encoding.csv"
        )


def test_reject_inconsistent_columns():
    malformed_content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs1001,1,12345,0.05,unexpected\n"
    )

    with pytest.raises(
        CSVParseError,
        match="unexpected number of columns"
    ):
        parse_csv(
            content=malformed_content,
            filename="malformed.csv"
        )