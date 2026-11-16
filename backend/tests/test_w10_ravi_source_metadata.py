"""Tests for Ravi's Week 10 source metadata preservation."""

from uuid import UUID

from app.services.typed_mapping_validator import (
    TypedMappingConfig,
    TypedTargetFieldRule,
    validate_typed_record,
)

SCHEMA_VERSION_ID = UUID(
    "66666666-6666-6666-6666-666666666666"
)


def build_config() -> TypedMappingConfig:
    return TypedMappingConfig(
        schema_configuration_version_id=(
            SCHEMA_VERSION_ID
        ),
        fields=(
            TypedTargetFieldRule(
                source_field="source_age",
                target_field="patient_age",
                target_type="integer",
                required=True,
                nullable=False,
                minimum=0,
                maximum=120,
            ),
        ),
    )


def test_accepted_record_preserves_source_metadata():
    original = {
        "source_age": "42",
    }

    result = validate_typed_record(
        original,
        config=build_config(),
        source_record_number=7,
        source_line=8,
    )

    assert result.accepted is True
    assert result.source_record_number == 7
    assert result.source_line == 8
    assert result.original_record == original

    assert result.target_values == {
        "patient_age": 42,
    }

    assert (
        result.schema_configuration_version_id
        == SCHEMA_VERSION_ID
    )


def test_rejection_preserves_original_source_record():
    original = {
        "source_age": "not-an-integer",
    }

    result = validate_typed_record(
        original,
        config=build_config(),
        source_record_number=12,
        source_line=15,
    )

    assert result.accepted is False

    assert result.source_record_number == 12
    assert result.source_line == 15
    assert result.original_record == original

    assert original == {
        "source_age": "not-an-integer",
    }


def test_rejection_preserves_source_and_target_fields():
    result = validate_typed_record(
        {
            "source_age": "bad-age",
        },
        config=build_config(),
        source_record_number=3,
        source_line=4,
    )

    assert result.accepted is False
    assert len(result.errors) == 1

    error = result.errors[0]

    assert error.source_field == "source_age"
    assert error.target_field == "patient_age"
    assert error.reason_code == "INVALID_INTEGER"


def test_range_rejection_preserves_mapping_metadata():
    result = validate_typed_record(
        {
            "source_age": "200",
        },
        config=build_config(),
        source_record_number=20,
        source_line=21,
    )

    assert result.accepted is False
    assert len(result.errors) == 1

    error = result.errors[0]

    assert error.source_field == "source_age"
    assert error.target_field == "patient_age"
    assert error.reason_code == "VALUE_OUT_OF_RANGE"

    assert result.source_record_number == 20
    assert result.source_line == 21


def test_missing_required_field_preserves_mapping_metadata():
    result = validate_typed_record(
        {},
        config=build_config(),
        source_record_number=30,
        source_line=31,
    )

    assert result.accepted is False
    assert len(result.errors) == 1

    error = result.errors[0]

    assert error.source_field == "source_age"
    assert error.target_field == "patient_age"
    assert error.reason_code == "REQUIRED_FIELD"


def test_original_record_is_defensively_copied():
    original = {
        "source_age": "42",
    }

    result = validate_typed_record(
        original,
        config=build_config(),
        source_record_number=1,
    )

    original["source_age"] = "99"

    assert result.original_record == {
        "source_age": "42",
    }


def test_source_line_may_be_absent_when_format_has_no_line():
    result = validate_typed_record(
        {
            "source_age": "42",
        },
        config=build_config(),
        source_record_number=1,
        source_line=None,
    )

    assert result.accepted is True
    assert result.source_record_number == 1
    assert result.source_line is None
