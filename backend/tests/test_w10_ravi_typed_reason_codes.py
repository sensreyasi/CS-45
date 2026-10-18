"""Tests for Ravi's Week 10 safe typed reason codes."""

from uuid import UUID

import pytest

from app.services.typed_mapping_contract import (
    TypedValidationIssue,
)
from app.services.typed_mapping_validator import (
    TypedMappingConfig,
    TypedTargetFieldRule,
    validate_typed_record,
)
from app.services.typed_reason_codes import (
    SAFE_TYPED_REASON_CODES,
    require_typed_reason_code,
)
from app.services.typed_value_converter import (
    convert_typed_value,
)

SCHEMA_VERSION_ID = UUID(
    "44444444-4444-4444-4444-444444444444"
)


def test_reason_code_catalogue_contains_required_codes():
    assert SAFE_TYPED_REASON_CODES == {
        "REQUIRED_FIELD",
        "INVALID_INTEGER",
        "INVALID_DECIMAL",
        "INVALID_DATE",
        "INVALID_BOOLEAN",
        "VALUE_OUT_OF_RANGE",
        "VALUE_NOT_ALLOWED",
        "UNMAPPED_REQUIRED_FIELD",
        "TARGET_CONSTRAINT_FAILED",
    }


def test_catalogue_accepts_known_safe_code():
    assert (
        require_typed_reason_code(
            "INVALID_INTEGER"
        )
        == "INVALID_INTEGER"
    )


def test_catalogue_rejects_unknown_reason_code():
    with pytest.raises(
        ValueError,
        match="Unsupported typed validation",
    ):
        require_typed_reason_code(
            "DATABASE_STACK_TRACE"
        )


def test_validation_issue_rejects_non_catalogued_code():
    with pytest.raises(
        ValueError,
        match="Unsupported typed validation",
    ):
        TypedValidationIssue(
            source_field="age",
            target_field="patient_age",
            reason_code="INTERNAL_SQL_ERROR",
            message="Internal failure",
        )


@pytest.mark.parametrize(
    ("target_type", "value", "expected_code"),
    [
        (
            "integer",
            "bad",
            "INVALID_INTEGER",
        ),
        (
            "decimal",
            "bad",
            "INVALID_DECIMAL",
        ),
        (
            "boolean",
            "bad",
            "INVALID_BOOLEAN",
        ),
        (
            "date",
            "bad",
            "INVALID_DATE",
        ),
    ],
)
def test_converter_only_emits_catalogued_codes(
    target_type,
    value,
    expected_code,
):
    result = convert_typed_value(
        value,
        target_type=target_type,
    )

    assert result.success is False
    assert result.reason_code == expected_code
    assert (
        result.reason_code
        in SAFE_TYPED_REASON_CODES
    )


def test_validator_only_emits_catalogued_codes():
    config = TypedMappingConfig(
        schema_configuration_version_id=(
            SCHEMA_VERSION_ID
        ),
        fields=(
            TypedTargetFieldRule(
                source_field="age",
                target_field="patient_age",
                target_type="integer",
                required=True,
                nullable=False,
                minimum=0,
                maximum=120,
            ),
        ),
    )

    result = validate_typed_record(
        {
            "age": "not-an-integer",
        },
        config=config,
        source_record_number=1,
    )

    assert result.accepted is False
    assert result.errors

    assert all(
        error.reason_code
        in SAFE_TYPED_REASON_CODES
        for error in result.errors
    )
