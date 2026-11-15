"""Tests for Ravi's Week 10 typed mapping validator."""

from datetime import date
from uuid import UUID

from app.services.typed_mapping_validator import (
    TypedMappingConfig,
    TypedTargetFieldRule,
    validate_typed_record,
)

SCHEMA_VERSION_ID = UUID(
    "33333333-3333-3333-3333-333333333333"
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
                min_length=3,
                max_length=20,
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


def reason_codes(result) -> set[str]:
    return {
        error.reason_code
        for error in result.errors
    }


def test_valid_record_maps_to_only_approved_target_fields():
    result = validate_typed_record(
        {
            "sample_code": " s-100 ",
            "source_age": "42",
            "status": " ACTIVE ",
            "collection_date": "2026-10-18",
        },
        config=build_config(),
        source_record_number=1,
        source_line=2,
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


def test_missing_required_field_is_rejected():
    result = validate_typed_record(
        {
            "sample_code": "S-100",
        },
        config=build_config(),
        source_record_number=1,
    )

    assert result.accepted is False
    assert "REQUIRED_FIELD" in reason_codes(
        result
    )


def test_invalid_integer_uses_deterministic_code():
    result = validate_typed_record(
        {
            "sample_code": "S-100",
            "source_age": "not-an-int",
        },
        config=build_config(),
        source_record_number=1,
    )

    assert result.accepted is False
    assert "INVALID_INTEGER" in reason_codes(
        result
    )


def test_numeric_range_is_validated():
    result = validate_typed_record(
        {
            "sample_code": "S-100",
            "source_age": "200",
        },
        config=build_config(),
        source_record_number=1,
    )

    assert "VALUE_OUT_OF_RANGE" in reason_codes(
        result
    )


def test_allowed_values_are_validated():
    result = validate_typed_record(
        {
            "sample_code": "S-100",
            "source_age": "20",
            "status": "unknown",
        },
        config=build_config(),
        source_record_number=1,
    )

    assert "VALUE_NOT_ALLOWED" in reason_codes(
        result
    )


def test_pattern_is_validated():
    result = validate_typed_record(
        {
            "sample_code": "BAD",
            "source_age": "20",
        },
        config=build_config(),
        source_record_number=1,
    )

    assert (
        "TARGET_CONSTRAINT_FAILED"
        in reason_codes(result)
    )


def test_length_is_validated():
    config = TypedMappingConfig(
        schema_configuration_version_id=(
            SCHEMA_VERSION_ID
        ),
        fields=(
            TypedTargetFieldRule(
                source_field="sample",
                target_field="sample_id",
                target_type="string",
                required=True,
                max_length=4,
            ),
        ),
    )

    result = validate_typed_record(
        {
            "sample": "TOO-LONG",
        },
        config=config,
        source_record_number=1,
    )

    assert (
        "TARGET_CONSTRAINT_FAILED"
        in reason_codes(result)
    )


def test_invalid_date_is_rejected():
    result = validate_typed_record(
        {
            "sample_code": "S-100",
            "source_age": "20",
            "collection_date": "18/10/2026",
        },
        config=build_config(),
        source_record_number=1,
    )

    assert "INVALID_DATE" in reason_codes(
        result
    )


def test_unknown_source_field_is_not_emitted():
    result = validate_typed_record(
        {
            "sample_code": "S-100",
            "source_age": "20",
            "secret_extra": "do-not-copy",
        },
        config=build_config(),
        source_record_number=1,
    )

    assert result.accepted is False
    assert "secret_extra" not in (
        result.target_values
    )
    assert (
        "TARGET_CONSTRAINT_FAILED"
        in reason_codes(result)
    )


def test_unmapped_required_target_is_rejected():
    config = TypedMappingConfig(
        schema_configuration_version_id=(
            SCHEMA_VERSION_ID
        ),
        fields=(
            TypedTargetFieldRule(
                source_field=None,
                target_field="required_target",
                target_type="string",
                required=True,
                nullable=False,
            ),
        ),
    )

    result = validate_typed_record(
        {},
        config=config,
        source_record_number=1,
    )

    assert result.accepted is False
    assert (
        "UNMAPPED_REQUIRED_FIELD"
        in reason_codes(result)
    )


def test_original_source_record_is_preserved():
    record = {
        "sample_code": "S-100",
        "source_age": "bad-age",
    }

    result = validate_typed_record(
        record,
        config=build_config(),
        source_record_number=7,
        source_line=8,
    )

    assert result.original_record == record
    assert result.source_record_number == 7
    assert result.source_line == 8
