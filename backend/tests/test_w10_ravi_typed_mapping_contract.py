"""Tests for Ravi's Week 10 typed-record contract."""

from uuid import UUID

import pytest

from app.services.typed_mapping_contract import (
    TypedRecordResult,
    TypedValidationIssue,
)

SCHEMA_VERSION_ID = UUID(
    "22222222-2222-2222-2222-222222222222"
)


def make_issue() -> TypedValidationIssue:
    return TypedValidationIssue(
        source_field="source_age",
        target_field="patient_age",
        reason_code="INVALID_INTEGER",
        message="Value must be an integer",
        value_preview="not-a-number",
    )


def test_accepted_result_preserves_typed_metadata():
    result = TypedRecordResult(
        schema_configuration_version_id=(
            SCHEMA_VERSION_ID
        ),
        source_record_number=4,
        source_line=5,
        original_record={
            "source_age": "21",
        },
        target_values={
            "patient_age": 21,
        },
        accepted=True,
    )

    assert result.validation_outcome == "accepted"
    assert result.source_record_number == 4
    assert result.source_line == 5
    assert (
        result.schema_configuration_version_id
        == SCHEMA_VERSION_ID
    )
    assert result.original_record == {
        "source_age": "21",
    }
    assert result.target_values == {
        "patient_age": 21,
    }
    assert result.errors == ()


def test_rejected_result_preserves_rejection_details():
    issue = make_issue()

    result = TypedRecordResult(
        schema_configuration_version_id=(
            SCHEMA_VERSION_ID
        ),
        source_record_number=7,
        source_line=8,
        original_record={
            "source_age": "not-a-number",
        },
        target_values={},
        accepted=False,
        errors=(issue,),
    )

    assert result.validation_outcome == "rejected"
    assert result.errors == (issue,)
    assert result.errors[0].source_field == (
        "source_age"
    )
    assert result.errors[0].target_field == (
        "patient_age"
    )
    assert result.errors[0].reason_code == (
        "INVALID_INTEGER"
    )


def test_original_record_is_copied_for_investigation():
    source = {
        "sample": {
            "age": "21",
        },
    }

    result = TypedRecordResult(
        schema_configuration_version_id=(
            SCHEMA_VERSION_ID
        ),
        source_record_number=1,
        source_line=2,
        original_record=source,
        target_values={
            "patient_age": 21,
        },
        accepted=True,
    )

    source["sample"]["age"] = "99"

    assert result.original_record == {
        "sample": {
            "age": "21",
        },
    }


def test_accepted_result_cannot_have_errors():
    with pytest.raises(
        ValueError,
        match="accepted records cannot",
    ):
        TypedRecordResult(
            schema_configuration_version_id=(
                SCHEMA_VERSION_ID
            ),
            source_record_number=1,
            source_line=2,
            original_record={},
            target_values={},
            accepted=True,
            errors=(make_issue(),),
        )


def test_rejected_result_requires_error():
    with pytest.raises(
        ValueError,
        match="rejected records must contain",
    ):
        TypedRecordResult(
            schema_configuration_version_id=(
                SCHEMA_VERSION_ID
            ),
            source_record_number=1,
            source_line=2,
            original_record={},
            target_values={},
            accepted=False,
        )


def test_source_record_number_must_be_positive():
    with pytest.raises(
        ValueError,
        match="source_record_number",
    ):
        TypedRecordResult(
            schema_configuration_version_id=(
                SCHEMA_VERSION_ID
            ),
            source_record_number=0,
            source_line=1,
            original_record={},
            target_values={},
            accepted=True,
        )


def test_source_line_must_be_positive_when_present():
    with pytest.raises(
        ValueError,
        match="source_line",
    ):
        TypedRecordResult(
            schema_configuration_version_id=(
                SCHEMA_VERSION_ID
            ),
            source_record_number=1,
            source_line=0,
            original_record={},
            target_values={},
            accepted=True,
        )
