"""Cross-format tests for Ravi's Week 10 typed mapping engine."""

import csv
from datetime import date
from pathlib import Path
from uuid import UUID

import pytest

from app.services.file_processor import iterate_records
from app.services.typed_mapping_validator import (
    TypedMappingConfig,
    TypedTargetFieldRule,
    validate_typed_record,
)

FIXTURE_DIR = (
    Path(__file__).parent
    / "fixtures"
    / "week10"
)

SCHEMA_VERSION_ID = UUID(
    "55555555-5555-5555-5555-555555555555"
)


FORMATS = (
    ("csv", "csv"),
    ("tsv", "tsv"),
    ("json", "json"),
    ("ndjson", "ndjson"),
)


def build_config() -> TypedMappingConfig:
    return TypedMappingConfig(
        schema_configuration_version_id=(
            SCHEMA_VERSION_ID
        ),
        fields=(
            TypedTargetFieldRule(
                source_field="sample_code",
                target_field="sample_id",
                target_type="string",
                required=True,
                nullable=False,
                pattern=r"S-[0-9]+",
                case_normalisation="upper",
            ),
            TypedTargetFieldRule(
                source_field="source_age",
                target_field="patient_age",
                target_type="integer",
                required=True,
                nullable=False,
                minimum=0,
                maximum=120,
            ),
            TypedTargetFieldRule(
                source_field="status",
                target_field="status",
                target_type="string",
                allowed_values=(
                    "active",
                    "inactive",
                ),
                case_normalisation="lower",
            ),
            TypedTargetFieldRule(
                source_field="collection_date",
                target_field="collection_date",
                target_type="date",
            ),
        ),
    )


def read_single_record(
    fixture_name: str,
    source_format: str,
):
    fixture_path = (
        FIXTURE_DIR / fixture_name
    )

    if source_format == "csv":
        with fixture_path.open(
            encoding="utf-8",
            newline="",
        ) as file_handle:
            rows = list(
                csv.DictReader(
                    file_handle
                )
            )

        assert len(rows) == 1

        return {
            "record_index": 1,
            "source_line": 2,
            "payload": dict(rows[0]),
            "parse_errors": [],
        }

    records = list(
        iterate_records(
            fixture_path,
            source_format,
        )
    )

    assert len(records) == 1

    record = records[0]

    assert record.get("parse_errors", []) == []

    return record


def validate_fixture(
    fixture_name: str,
    source_format: str,
):
    record = read_single_record(
        fixture_name,
        source_format,
    )

    payload = record["payload"]

    assert isinstance(payload, dict)

    return validate_typed_record(
        payload,
        config=build_config(),
        source_record_number=int(
            record["record_index"]
        ),
        source_line=record.get(
            "source_line"
        ),
    )


@pytest.mark.parametrize(
    ("extension", "source_format"),
    FORMATS,
)
def test_equivalent_valid_records_produce_same_typed_values(
    extension,
    source_format,
):
    result = validate_fixture(
        f"ravi_typed_valid.{extension}",
        source_format,
    )

    assert result.accepted is True

    assert result.target_values == {
        "sample_id": "S-100",
        "patient_age": 42,
        "status": "active",
        "collection_date": date(
            2026,
            10,
            18,
        ),
    }


def test_all_formats_produce_identical_typed_output():
    outputs = []

    for extension, source_format in FORMATS:
        result = validate_fixture(
            f"ravi_typed_valid.{extension}",
            source_format,
        )

        outputs.append(
            result.target_values
        )

    assert outputs
    assert all(
        output == outputs[0]
        for output in outputs
    )


@pytest.mark.parametrize(
    ("extension", "source_format"),
    FORMATS,
)
def test_equivalent_invalid_records_have_same_reason_codes(
    extension,
    source_format,
):
    result = validate_fixture(
        f"ravi_typed_invalid.{extension}",
        source_format,
    )

    assert result.accepted is False

    codes = {
        error.reason_code
        for error in result.errors
    }

    assert codes == {
        "TARGET_CONSTRAINT_FAILED",
        "INVALID_INTEGER",
        "VALUE_NOT_ALLOWED",
        "INVALID_DATE",
    }


def test_all_formats_produce_equivalent_rejections():
    outcomes = []

    for extension, source_format in FORMATS:
        result = validate_fixture(
            f"ravi_typed_invalid.{extension}",
            source_format,
        )

        outcomes.append(
            {
                error.reason_code
                for error in result.errors
            }
        )

    assert outcomes
    assert all(
        outcome == outcomes[0]
        for outcome in outcomes
    )


@pytest.mark.parametrize(
    ("extension", "source_format"),
    FORMATS,
)
def test_original_source_record_remains_available(
    extension,
    source_format,
):
    result = validate_fixture(
        f"ravi_typed_invalid.{extension}",
        source_format,
    )

    assert result.original_record == {
        "sample_code": "BAD",
        "source_age": "bad-age",
        "status": "unknown",
        "collection_date": "18/10/2026",
    }
