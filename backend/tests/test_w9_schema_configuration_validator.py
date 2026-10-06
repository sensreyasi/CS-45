from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest

from app.schemas.schema_configuration import (
    SchemaConfigurationVersion,
    ValidateSchemaSampleRequest,
)
from app.services.record_validator import (
    validate_record_with_config,
)
from app.services.schema_configuration_contract import (
    SchemaConfigurationNotFoundError,
)
from app.services.schema_configuration_validator import (
    SchemaConfigurationAdapterError,
    SchemaConfigurationSampleValidator,
    schema_configuration_to_validation_config,
)


def build_version(
    *,
    is_active: bool = True,
    validation_rules: list[dict] | None = None,
    transformations: list[dict] | None = None,
) -> SchemaConfigurationVersion:
    return SchemaConfigurationVersion(
        id=uuid4(),
        configuration_id=uuid4(),
        version=1,
        description="Week 9 adapter test",
        format="TSV",
        delimiter="\t",
        has_header=True,
        encoding="utf-8",
        fields=[
            {
                "source_name": "sample_code",
                "target_name": "sample_id",
                "data_type": "string",
                "required": True,
                "nullable": False,
            },
            {
                "source_name": "source_age",
                "target_name": "patient_age",
                "data_type": "integer",
                "required": False,
                "nullable": True,
            },
        ],
        validation_rules=validation_rules or [],
        transformations=transformations or [],
        is_active=is_active,
        created_by="w9-ravi-test",
        created_at=datetime.now(timezone.utc),
    )


def test_adapter_builds_mapping_and_validation_rules():
    version = build_version(
        validation_rules=[
            {
                "name": "minimum",
                "parameters": {
                    "field": "source_age",
                    "value": 18,
                },
            }
        ],
        transformations=[
            {
                "name": "trim_whitespace",
                "parameters": {},
            },
            {
                "name": "blank_to_null",
                "parameters": {
                    "enabled": True,
                },
            },
        ],
    )

    config = schema_configuration_to_validation_config(version)

    assert config.required_columns == ["sample_id"]
    assert config.source_required_columns == ["sample_code"]
    assert config.expected_columns == [
        "sample_id",
        "patient_age",
    ]
    assert config.reject_unexpected_columns is True
    assert config.missing_required_reason_code == "MISSING_REQUIRED_FIELD"
    assert config.transformations.rename_columns == {
        "sample_code": "sample_id",
        "source_age": "patient_age",
    }
    assert config.transformations.trim_whitespace is True
    assert config.transformations.blank_to_null is True
    assert config.transformations.cast_types is True
    assert config.rules["sample_id"].type == "string"
    assert config.rules["sample_id"].required is True
    assert config.rules["patient_age"].type == "integer"
    assert config.rules["patient_age"].nullable is True
    assert config.rules["patient_age"].minimum == 18
    assert config.config_version == (f"schema-configuration:{version.id}")


def test_adapter_configuration_drives_runtime_validator():
    version = build_version(
        validation_rules=[
            {
                "name": "minimum",
                "parameters": {
                    "field": "patient_age",
                    "value": 18,
                },
            }
        ],
        transformations=[
            {
                "name": "trim",
                "parameters": {},
            }
        ],
    )
    config = schema_configuration_to_validation_config(version)

    result = validate_record_with_config(
        {
            "sample_code": " sample-001 ",
            "source_age": "21",
        },
        config,
    )

    assert result["accepted"] is True
    assert result["errors"] == []
    assert result["record"] == {
        "sample_id": "sample-001",
        "patient_age": 21,
    }


def test_adapter_rejects_inactive_version():
    version = build_version(is_active=False)

    with pytest.raises(
        SchemaConfigurationAdapterError,
        match="inactive",
    ):
        schema_configuration_to_validation_config(version)


@pytest.mark.parametrize(
    ("validation_rules", "transformations", "message"),
    [
        (
            [
                {
                    "name": "unsupported-rule",
                    "parameters": {},
                }
            ],
            [],
            "Unsupported validation rule",
        ),
        (
            [],
            [
                {
                    "name": "execute-script",
                    "parameters": {},
                }
            ],
            "Unsupported transformation",
        ),
        (
            [
                {
                    "name": "minimum",
                    "parameters": {
                        "field": "unknown_field",
                        "value": 1,
                    },
                }
            ],
            [],
            "unknown field",
        ),
    ],
)
def test_adapter_rejects_unsupported_declarations(
    validation_rules,
    transformations,
    message,
):
    version = build_version(
        validation_rules=validation_rules,
        transformations=transformations,
    )

    with pytest.raises(
        SchemaConfigurationAdapterError,
        match=message,
    ):
        schema_configuration_to_validation_config(version)


def test_schema_validator_uses_week9_reason_codes():
    version = build_version()
    config = schema_configuration_to_validation_config(version)

    result = validate_record_with_config(
        {
            "source_age": "21",
            "unexpected_value": "not configured",
        },
        config,
    )

    reason_codes = {error["reason_code"] for error in result["errors"]}

    assert result["accepted"] is False
    assert "MISSING_REQUIRED_FIELD" in reason_codes
    assert "UNEXPECTED_FIELD" in reason_codes


def test_schema_validator_reports_mapping_collision():
    version = build_version()
    config = schema_configuration_to_validation_config(version)
    original = {
        "sample_code": "source-value",
        "sample_id": "target-value",
    }

    result = validate_record_with_config(
        original,
        config,
    )

    assert result["accepted"] is False
    assert result["record"] == original
    assert result["errors"][0]["reason_code"] == ("FIELD_MAPPING_FAILED")


def test_schema_validator_sanitises_transformation_failure():
    version = build_version()
    config = schema_configuration_to_validation_config(version)

    with patch(
        "app.services.record_validator.transform_record",
        side_effect=ValueError("sensitive internal implementation detail"),
    ):
        result = validate_record_with_config(
            {"sample_code": "sample-001"},
            config,
        )

    assert result["accepted"] is False
    assert result["errors"] == [
        {
            "field_path": "$",
            "reason_code": "TRANSFORMATION_FAILED",
            "message": "Configured transformation failed",
            "value_preview": None,
        }
    ]
    assert "sensitive" not in str(result["errors"])


def test_adapter_allows_inactive_version_for_existing_job():
    version = build_version(is_active=False)

    config = schema_configuration_to_validation_config(
        version,
        require_active=False,
    )

    assert config.required_columns == ["sample_id"]
    assert config.config_version == (f"schema-configuration:{version.id}")


def test_sample_validator_counts_accepted_and_rejected_records():
    version = build_version()
    repository = Mock()
    repository.get_configuration.return_value = SimpleNamespace(
        active_version_id=version.id
    )
    repository.get_configuration_version.return_value = version

    validator = SchemaConfigurationSampleValidator(repository)

    result = validator.validate_sample(
        principal_sub="w9-admin-01",
        configuration_id=version.configuration_id,
        request=ValidateSchemaSampleRequest(
            records=[
                {
                    "sample_code": "sample-001",
                    "source_age": "21",
                },
                {
                    "sample_code": "sample-002",
                    "source_age": "invalid-age",
                },
            ]
        ),
    )

    assert result.valid is False
    assert result.accepted_records == 1
    assert result.rejected_records == 1
    assert any("INVALID_TYPE" in error for error in result.errors)

    repository.get_configuration.assert_called_once_with(
        "w9-admin-01",
        version.configuration_id,
    )
    repository.get_configuration_version.assert_called_once_with(version.id)


def test_sample_validator_rejects_missing_configuration():
    repository = Mock()
    repository.get_configuration.return_value = None

    validator = SchemaConfigurationSampleValidator(repository)

    with pytest.raises(
        SchemaConfigurationNotFoundError,
        match="not found",
    ):
        validator.validate_sample(
            principal_sub="w9-admin-01",
            configuration_id=uuid4(),
            request=ValidateSchemaSampleRequest(
                records=[
                    {
                        "sample_code": "sample-001",
                    }
                ]
            ),
        )

    repository.get_configuration_version.assert_not_called()
