import pytest

from app.schemas.validation_config import (
    FieldValidationRule,
    TransformationConfig,
    ValidationConfig,
    default_scientific_validation_config,
)
from app.services.record_validator import (
    CSVValidationError,
    validate_record,
    validate_record_with_config,
    validate_required_columns,
)


def test_default_config_returns_structured_error():
    config = default_scientific_validation_config()

    record = {
        "variant_id": "rs1001",
        "chromosome": "1",
        "position": "12345",
        "p_value": "1.2",
    }

    errors = validate_record(record, config)

    assert len(errors) == 1
    assert errors[0]["field_path"] == "p_value"
    assert errors[0]["reason_code"] == "MAXIMUM_VALUE"

def test_structured_error_uses_value_preview():
    config = default_scientific_validation_config()

    errors = validate_record(
        {
            "variant_id": "rs1001",
            "chromosome": "1",
            "position": "12345",
            "p_value": "1.2",
        },
        config,
    )

    assert errors == [
        {
            "field_path": "p_value",
            "reason_code": "MAXIMUM_VALUE",
            "message": (
                "Value must be less than or equal to 1"
            ),
            "value_preview": "1.2",
        }
    ]

    assert "value" not in errors[0]


def test_sensitive_value_preview_is_redacted():
    config = ValidationConfig(
        rules={
            "api_token": FieldValidationRule(
                required=True,
                type="integer",
            ),
        },
    )

    errors = validate_record(
        {
            "api_token": "private-token-value",
        },
        config,
    )

    assert len(errors) == 1
    assert errors[0]["reason_code"] == "INVALID_TYPE"
    assert errors[0]["value_preview"] == "[REDACTED]"


def test_value_preview_is_limited_to_200_characters():
    config = ValidationConfig(
        rules={
            "sample_code": FieldValidationRule(
                required=True,
                type="integer",
            ),
        },
    )

    errors = validate_record(
        {
            "sample_code": "x" * 250,
        },
        config,
    )

    value_preview = errors[0]["value_preview"]

    assert value_preview is not None
    assert len(value_preview) == 200
    assert value_preview.endswith("...")

def test_custom_dataset_rules_are_not_hard_coded():
    config = ValidationConfig(
        required_columns=[
            "gene_id",
            "score",
        ],
        rules={
            "gene_id": FieldValidationRule(
                required=True,
                type="string",
            ),
            "score": FieldValidationRule(
                required=True,
                type="float",
                minimum=0,
            ),
        },
    )

    record = {
        "gene_id": "GENE-001",
        "score": "5.5",
    }

    errors = validate_record(
        record,
        config,
    )

    assert errors == []


def test_trim_whitespace_and_cast_types():
    config = ValidationConfig(
        rules={
            "gene_id": FieldValidationRule(
                required=True,
                type="string",
            ),
            "score": FieldValidationRule(
                required=True,
                type="float",
            ),
        },
        transformations=TransformationConfig(
            trim_whitespace=True,
            cast_types=True,
        ),
    )

    record = {
        "gene_id": "  GENE-001  ",
        "score": " 2.5 ",
    }

    result = validate_record_with_config(
        record,
        config,
    )

    assert result["accepted"] is True
    assert result["record"]["gene_id"] == "GENE-001"
    assert result["record"]["score"] == 2.5


def test_blank_string_becomes_null():
    config = ValidationConfig(
        rules={
            "gene_id": FieldValidationRule(
                required=True,
                nullable=False,
                type="string",
            ),
        },
        transformations=TransformationConfig(
            trim_whitespace=True,
            blank_to_null=True,
        ),
    )

    result = validate_record_with_config(
        {
            "gene_id": "   ",
        },
        config,
    )

    assert result["accepted"] is False

    error = result["errors"][0]

    assert error["field_path"] == "gene_id"
    assert error["reason_code"] == "NULL_NOT_ALLOWED"


def test_missing_and_null_are_different():
    config = ValidationConfig(
        rules={
            "gene_id": FieldValidationRule(
                required=True,
                nullable=False,
                type="string",
            ),
        },
    )

    missing_result = validate_record_with_config(
        {},
        config,
    )

    null_result = validate_record_with_config(
        {
            "gene_id": None,
        },
        config,
    )

    assert (
        missing_result["errors"][0]["reason_code"]
        == "REQUIRED_FIELD"
    )

    assert (
        null_result["errors"][0]["reason_code"]
        == "NULL_NOT_ALLOWED"
    )


def test_configured_column_rename():
    config = ValidationConfig(
        rules={
            "gene_id": FieldValidationRule(
                required=True,
                type="string",
            ),
        },
        transformations=TransformationConfig(
            rename_columns={
                "gene": "gene_id",
            },
        ),
    )

    result = validate_record_with_config(
        {
            "gene": "GENE-001",
        },
        config,
    )

    assert result["accepted"] is True
    assert result["record"]["gene_id"] == "GENE-001"
    assert "gene" not in result["record"]


def test_nested_json_field_path():
    config = ValidationConfig(
        rules={
            "gene.score": FieldValidationRule(
                required=True,
                type="float",
                minimum=0,
            ),
        },
        transformations=TransformationConfig(
            trim_whitespace=True,
            cast_types=True,
        ),
    )

    record = {
        "gene": {
            "score": "-4",
        },
    }

    errors = validate_record(
        record,
        config,
    )

    assert len(errors) == 1
    assert errors[0]["field_path"] == "gene.score"
    assert errors[0]["reason_code"] == "MINIMUM_VALUE"


def test_multiple_errors_for_one_record():
    config = default_scientific_validation_config()

    record = {
        "variant_id": "",
        "chromosome": "1",
        "position": "-4",
        "p_value": "1.5",
    }

    errors = validate_record(
        record,
        config,
    )

    assert len(errors) == 3

    codes = {
        error["reason_code"]
        for error in errors
    }

    assert codes == {
        "NULL_NOT_ALLOWED",
        "MINIMUM_VALUE",
        "MAXIMUM_VALUE",
    }


def test_configurable_required_columns():
    config = ValidationConfig(
        required_columns=[
            "gene_id",
            "score",
        ],
    )

    with pytest.raises(
        CSVValidationError,
        match="score",
    ):
        validate_required_columns(
            ["gene_id"],
            config,
        )
def test_nested_transformation_preserves_original_record():
    config = ValidationConfig(
        rules={
            "gene.score": FieldValidationRule(
                required=True,
                type="float",
            ),
        },
        transformations=TransformationConfig(
            trim_whitespace=True,
            cast_types=True,
        ),
    )

    original_record = {
        "gene": {
            "score": " 2.5 ",
        },
    }

    result = validate_record_with_config(
        original_record,
        config,
    )

    assert result["accepted"] is True

    assert (
        result["record"]["gene"]["score"]
        == 2.5
    )

    assert (
        original_record["gene"]["score"]
        == " 2.5 "
    )
def test_decimal_value_is_not_silently_cast_to_integer():
    config = ValidationConfig(
        rules={
            "position": FieldValidationRule(
                required=True,
                type="integer",
            ),
        },
        transformations=TransformationConfig(
            cast_types=True,
        ),
    )

    result = validate_record_with_config(
        {
            "position": 1.5,
        },
        config,
    )

    assert result["accepted"] is False
    assert len(result["errors"]) == 1

    assert (
        result["errors"][0]["field_path"]
        == "position"
    )

    assert (
        result["errors"][0]["reason_code"]
        == "INVALID_TYPE"
    )

    assert result["record"]["position"] == 1.5

@pytest.mark.parametrize(
    (
        "expected_type",
        "value",
        "expected_accepted",
    ),
    [
        ("string", "value", True),
        ("string", 123, False),
        ("integer", 123, True),
        ("integer", "123", False),
        ("integer", True, False),
        ("float", 1.5, True),
        ("float", 1, True),
        ("float", "1.5", False),
        ("boolean", True, True),
        ("boolean", "true", False),
    ],
)
def test_type_validation_without_casting(
    expected_type,
    value,
    expected_accepted,
):
    config = ValidationConfig(
        rules={
            "value": FieldValidationRule(
                required=True,
                type=expected_type,
            ),
        },
        transformations=TransformationConfig(
            cast_types=False,
        ),
    )

    result = validate_record_with_config(
        {
            "value": value,
        },
        config,
    )

    assert (
        result["accepted"]
        is expected_accepted
    )

    if expected_accepted:
        assert result["errors"] == []

    else:
        assert len(result["errors"]) == 1
        assert (
            result["errors"][0]["reason_code"]
            == "INVALID_TYPE"
        )

def test_required_columns_are_enforced_without_rule():
    config = ValidationConfig(
        required_columns=[
            "gene_id",
        ],
        rules={},
    )

    result = validate_record_with_config(
        {},
        config,
    )

    assert result["accepted"] is False
    assert result["errors"] == [
        {
            "field_path": "gene_id",
            "reason_code": "REQUIRED_FIELD",
            "message": (
                "Required field is missing"
            ),
            "value_preview": None,
        }
    ]


def test_required_column_does_not_duplicate_rule_error():
    config = ValidationConfig(
        required_columns=[
            "gene_id",
        ],
        rules={
            "gene_id": FieldValidationRule(
                required=True,
                type="string",
            ),
        },
    )

    result = validate_record_with_config(
        {},
        config,
    )

    assert result["accepted"] is False
    assert len(result["errors"]) == 1
    assert (
        result["errors"][0]["reason_code"]
        == "REQUIRED_FIELD"
    )
