"""Adapt immutable schema configurations to the runtime validator."""

from typing import Any
from uuid import UUID

from app.schemas.schema_configuration import (
    SchemaConfigurationVersion,
    ValidateSchemaSampleRequest,
    ValidateSchemaSampleResponse,
)
from app.schemas.validation_config import (
    FieldValidationRule,
    TransformationConfig,
    ValidationConfig,
)
from app.services.record_validator import (
    validate_record_with_config,
)
from app.services.schema_configuration_contract import (
    SchemaConfigurationNotFoundError,
)
from app.services.schema_configuration_repository import (
    SqlAlchemySchemaConfigurationRepository,
)


class SchemaConfigurationAdapterError(ValueError):
    """Raised when a schema declaration cannot be executed safely."""


def _normalise_declaration_name(name: str) -> str:
    return name.strip().lower().replace("-", "_")


def _read_enabled(
    parameters: dict[str, object],
) -> bool:
    unexpected = set(parameters) - {"enabled"}

    if unexpected:
        names = ", ".join(sorted(unexpected))
        raise SchemaConfigurationAdapterError(
            f"Unsupported transformation parameters: {names}"
        )

    enabled = parameters.get("enabled", True)

    if not isinstance(enabled, bool):
        raise SchemaConfigurationAdapterError(
            "Transformation parameter 'enabled' must be boolean"
        )

    return enabled


def _resolve_target_field(
    configured_field: object,
    source_to_target: dict[str, str],
    target_names: set[str],
) -> str:
    if not isinstance(configured_field, str):
        raise SchemaConfigurationAdapterError(
            "Validation rule parameter 'field' must be a string"
        )

    cleaned = configured_field.strip()

    if cleaned in source_to_target:
        return source_to_target[cleaned]

    if cleaned in target_names:
        return cleaned

    raise SchemaConfigurationAdapterError(
        f"Validation rule references unknown field: {cleaned}"
    )


def _read_numeric_rule(
    rule_name: str,
    parameters: dict[str, object],
    source_to_target: dict[str, str],
    target_names: set[str],
) -> tuple[str, float | int]:
    unexpected = set(parameters) - {"field", "value"}

    if unexpected:
        names = ", ".join(sorted(unexpected))
        raise SchemaConfigurationAdapterError(
            f"Unsupported {rule_name} parameters: {names}"
        )

    if "field" not in parameters or "value" not in parameters:
        raise SchemaConfigurationAdapterError(
            f"{rule_name} requires 'field' and 'value'"
        )

    target_field = _resolve_target_field(
        parameters["field"],
        source_to_target,
        target_names,
    )
    value = parameters["value"]

    if isinstance(value, bool) or not isinstance(
        value,
        (int, float),
    ):
        raise SchemaConfigurationAdapterError(
            f"{rule_name} parameter 'value' must be numeric"
        )

    return target_field, value


def schema_configuration_to_validation_config(
    version: SchemaConfigurationVersion,
    *,
    require_active: bool = True,
) -> ValidationConfig:
    """
    Translate an immutable schema version into runtime validation rules.

    The returned configuration contains no SQLAlchemy objects and can
    therefore be tested with mock or API-level configuration snapshots.
    """

    if require_active and not version.is_active:
        raise SchemaConfigurationAdapterError(
            "Schema configuration version is inactive"
        )

    required_columns: list[str] = []
    rules: dict[str, FieldValidationRule] = {}
    rename_columns: dict[str, str] = {}
    source_to_target: dict[str, str] = {}
    source_required_columns: list[str] = []

    for field in version.fields:
        source_to_target[field.source_name] = field.target_name

        if field.source_name != field.target_name:
            rename_columns[field.source_name] = field.target_name

        if field.required:
            source_required_columns.append(field.source_name)
            required_columns.append(field.target_name)

        rules[field.target_name] = FieldValidationRule(
            required=field.required,
            nullable=field.nullable,
            type=field.data_type,
        )

    trim_whitespace = False
    blank_to_null = False
    cast_types = True

    for declaration in version.transformations:
        name = _normalise_declaration_name(declaration.name)
        enabled = _read_enabled(declaration.parameters)

        if name in {"trim", "trim_whitespace"}:
            trim_whitespace = enabled
        elif name == "blank_to_null":
            blank_to_null = enabled
        elif name == "cast_types":
            cast_types = enabled
        else:
            raise SchemaConfigurationAdapterError(
                f"Unsupported transformation: {declaration.name}"
            )

    target_names = set(rules)

    for declaration in version.validation_rules:
        name = _normalise_declaration_name(declaration.name)

        if name not in {"minimum", "maximum"}:
            raise SchemaConfigurationAdapterError(
                f"Unsupported validation rule: {declaration.name}"
            )

        target_field, value = _read_numeric_rule(
            rule_name=name,
            parameters=declaration.parameters,
            source_to_target=source_to_target,
            target_names=target_names,
        )
        current_rule = rules[target_field]
        update: dict[str, Any] = {
            name: value,
        }

        rules[target_field] = current_rule.model_copy(update=update)

    return ValidationConfig(
        required_columns=required_columns,
        expected_columns=list(rules),
        reject_unexpected_columns=True,
        missing_required_reason_code=("MISSING_REQUIRED_FIELD"),
        rules=rules,
        transformations=TransformationConfig(
            trim_whitespace=trim_whitespace,
            blank_to_null=blank_to_null,
            rename_columns=rename_columns,
            cast_types=cast_types,
        ),
        config_version=(f"schema-configuration:{version.id}"),
        source_required_columns=(source_required_columns),
    )


class SchemaConfigurationSampleValidator:
    """Validate sample records using an accessible active version."""

    def __init__(
        self,
        repository: SqlAlchemySchemaConfigurationRepository,
    ):
        self.repository = repository

    def validate_sample(
        self,
        principal_sub: str,
        configuration_id: UUID,
        request: ValidateSchemaSampleRequest,
    ) -> ValidateSchemaSampleResponse:
        configuration = self.repository.get_configuration(
            principal_sub,
            configuration_id,
        )

        if configuration is None or configuration.active_version_id is None:
            raise SchemaConfigurationNotFoundError("Schema configuration not found")

        version = self.repository.get_configuration_version(
            configuration.active_version_id
        )

        if version is None:
            raise SchemaConfigurationNotFoundError(
                "Schema configuration version not found"
            )

        validation_config = schema_configuration_to_validation_config(version)

        accepted_records = 0
        errors: list[str] = []

        for record_index, record in enumerate(
            request.records,
            start=1,
        ):
            result = validate_record_with_config(
                record,
                validation_config,
            )

            if result["accepted"]:
                accepted_records += 1
                continue

            for error in result["errors"]:
                field_path = error.get(
                    "field_path",
                    "$",
                )
                reason_code = error.get(
                    "reason_code",
                    "VALIDATION_ERROR",
                )
                message = error.get(
                    "message",
                    "Record validation failed",
                )

                errors.append(
                    f"record {record_index}: {field_path}: {reason_code}: {message}"
                )

        rejected_records = len(request.records) - accepted_records

        return ValidateSchemaSampleResponse(
            valid=rejected_records == 0,
            accepted_records=accepted_records,
            rejected_records=rejected_records,
            errors=errors,
        )
