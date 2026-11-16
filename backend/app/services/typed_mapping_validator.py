"""Week 10 typed source-to-target mapping and validation."""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.services.typed_mapping_contract import (
    TypedRecordResult,
    TypedValidationIssue,
)
from app.services.typed_reason_codes import (
    TypedReasonCode,
)
from app.services.typed_value_converter import (
    CaseNormalisation,
    TargetType,
    convert_typed_value,
)


@dataclass(frozen=True, slots=True)
class TypedTargetFieldRule:
    """Validation and mapping rules for one approved target field."""

    target_field: str
    target_type: TargetType
    source_field: str | None = None
    required: bool = False
    nullable: bool = True
    minimum: int | float | Decimal | None = None
    maximum: int | float | Decimal | None = None
    min_length: int | None = None
    max_length: int | None = None
    allowed_values: tuple[Any, ...] = ()
    pattern: str | None = None
    case_normalisation: CaseNormalisation | None = None

    def __post_init__(self) -> None:
        if (
            not isinstance(self.target_field, str)
            or not self.target_field.strip()
        ):
            raise ValueError(
                "target_field must be a non-empty string"
            )

        if self.source_field is not None and (
            not isinstance(self.source_field, str)
            or not self.source_field.strip()
        ):
            raise ValueError(
                "source_field must be a non-empty string"
            )

        if (
            self.min_length is not None
            and self.min_length < 0
        ):
            raise ValueError(
                "min_length cannot be negative"
            )

        if (
            self.max_length is not None
            and self.max_length < 0
        ):
            raise ValueError(
                "max_length cannot be negative"
            )

        if (
            self.min_length is not None
            and self.max_length is not None
            and self.min_length > self.max_length
        ):
            raise ValueError(
                "min_length cannot exceed max_length"
            )

        if (
            self.minimum is not None
            and self.maximum is not None
            and self.minimum > self.maximum
        ):
            raise ValueError(
                "minimum cannot exceed maximum"
            )

        if self.pattern is not None:
            re.compile(self.pattern)


@dataclass(frozen=True, slots=True)
class TypedMappingConfig:
    """Immutable target mapping rules for one schema version."""

    schema_configuration_version_id: UUID
    fields: tuple[TypedTargetFieldRule, ...]
    reject_unknown_source_fields: bool = True

    def __post_init__(self) -> None:
        if not isinstance(
            self.schema_configuration_version_id,
            UUID,
        ):
            raise TypeError(
                "schema_configuration_version_id must be a UUID"
            )

        if not self.fields:
            raise ValueError(
                "fields must contain at least one target field"
            )

        target_names = [
            field.target_field
            for field in self.fields
        ]

        if len(target_names) != len(set(target_names)):
            raise ValueError(
                "target fields must be unique"
            )

        source_names = [
            field.source_field
            for field in self.fields
            if field.source_field is not None
        ]

        if len(source_names) != len(set(source_names)):
            raise ValueError(
                "source fields must be unique"
            )


def _issue(
    *,
    source_field: str | None,
    target_field: str | None,
    reason_code: TypedReasonCode,
    message: str,
    value: Any = None,
) -> TypedValidationIssue:
    preview = None

    if value is not None:
        preview = str(value)

        if len(preview) > 200:
            preview = preview[:197] + "..."

    return TypedValidationIssue(
        source_field=source_field,
        target_field=target_field,
        reason_code=reason_code,
        message=message,
        value_preview=preview,
    )


def _is_numeric(value: Any) -> bool:
    return (
        isinstance(
            value,
            (int, float, Decimal),
        )
        and not isinstance(value, bool)
    )


def _validate_constraints(
    *,
    rule: TypedTargetFieldRule,
    value: Any,
) -> list[TypedValidationIssue]:
    issues: list[TypedValidationIssue] = []

    if value is None:
        return issues

    if (
        rule.minimum is not None
        and _is_numeric(value)
        and value < rule.minimum
    ):
        issues.append(
            _issue(
                source_field=rule.source_field,
                target_field=rule.target_field,
                reason_code="VALUE_OUT_OF_RANGE",
                message="Value is below the allowed range",
                value=value,
            )
        )

    if (
        rule.maximum is not None
        and _is_numeric(value)
        and value > rule.maximum
    ):
        issues.append(
            _issue(
                source_field=rule.source_field,
                target_field=rule.target_field,
                reason_code="VALUE_OUT_OF_RANGE",
                message="Value is above the allowed range",
                value=value,
            )
        )

    if (
        rule.min_length is not None
        or rule.max_length is not None
    ):
        if not isinstance(value, str):
            issues.append(
                _issue(
                    source_field=rule.source_field,
                    target_field=rule.target_field,
                    reason_code="TARGET_CONSTRAINT_FAILED",
                    message=(
                        "Length constraint requires "
                        "a string value"
                    ),
                    value=value,
                )
            )
        else:
            if (
                rule.min_length is not None
                and len(value) < rule.min_length
            ):
                issues.append(
                    _issue(
                        source_field=rule.source_field,
                        target_field=rule.target_field,
                        reason_code=(
                            "TARGET_CONSTRAINT_FAILED"
                        ),
                        message=(
                            "Value is shorter than "
                            "the allowed length"
                        ),
                        value=value,
                    )
                )

            if (
                rule.max_length is not None
                and len(value) > rule.max_length
            ):
                issues.append(
                    _issue(
                        source_field=rule.source_field,
                        target_field=rule.target_field,
                        reason_code=(
                            "TARGET_CONSTRAINT_FAILED"
                        ),
                        message=(
                            "Value is longer than "
                            "the allowed length"
                        ),
                        value=value,
                    )
                )

    if (
        rule.allowed_values
        and value not in rule.allowed_values
    ):
        issues.append(
            _issue(
                source_field=rule.source_field,
                target_field=rule.target_field,
                reason_code="VALUE_NOT_ALLOWED",
                message="Value is not in the allowed set",
                value=value,
            )
        )

    if (
        rule.pattern is not None
        and (
            not isinstance(value, str)
            or re.fullmatch(
                rule.pattern,
                value,
            )
            is None
        )
    ):
        issues.append(
            _issue(
                source_field=rule.source_field,
                target_field=rule.target_field,
                reason_code="TARGET_CONSTRAINT_FAILED",
                message=(
                    "Value does not match "
                    "the required pattern"
                ),
                value=value,
            )
        )

    return issues


def validate_typed_record(
    record: Mapping[str, Any],
    *,
    config: TypedMappingConfig,
    source_record_number: int,
    source_line: int | None = None,
) -> TypedRecordResult:
    """Map, convert and validate one format-neutral source record."""

    if not isinstance(record, Mapping):
        raise TypeError(
            "record must be a mapping"
        )

    issues: list[TypedValidationIssue] = []
    target_values: dict[str, Any] = {}

    mapped_source_fields = {
        field.source_field
        for field in config.fields
        if field.source_field is not None
    }

    if config.reject_unknown_source_fields:
        for source_name, value in record.items():
            if source_name not in mapped_source_fields:
                issues.append(
                    _issue(
                        source_field=str(source_name),
                        target_field=None,
                        reason_code=(
                            "TARGET_CONSTRAINT_FAILED"
                        ),
                        message=(
                            "Source field is not mapped "
                            "to an approved target field"
                        ),
                        value=value,
                    )
                )

    for rule in config.fields:
        if rule.source_field is None:
            if rule.required:
                issues.append(
                    _issue(
                        source_field=None,
                        target_field=rule.target_field,
                        reason_code=(
                            "UNMAPPED_REQUIRED_FIELD"
                        ),
                        message=(
                            "Required target field has "
                            "no source mapping"
                        ),
                    )
                )

            continue

        if rule.source_field not in record:
            if rule.required:
                issues.append(
                    _issue(
                        source_field=rule.source_field,
                        target_field=rule.target_field,
                        reason_code="REQUIRED_FIELD",
                        message="Required field is missing",
                    )
                )

            continue

        source_value = record[rule.source_field]

        conversion = convert_typed_value(
            source_value,
            target_type=rule.target_type,
            trim_whitespace=True,
            blank_to_null=True,
            case_normalisation=(
                rule.case_normalisation
            ),
        )

        if not conversion.success:
            issues.append(
                _issue(
                    source_field=rule.source_field,
                    target_field=rule.target_field,
                    reason_code=(
                        conversion.reason_code
                        or "TARGET_CONSTRAINT_FAILED"
                    ),
                    message=(
                        conversion.message
                        or "Target conversion failed"
                    ),
                    value=source_value,
                )
            )

            continue

        typed_value = conversion.value

        if typed_value is None:
            if rule.required or not rule.nullable:
                issues.append(
                    _issue(
                        source_field=rule.source_field,
                        target_field=rule.target_field,
                        reason_code="REQUIRED_FIELD",
                        message=(
                            "Required field cannot be null"
                        ),
                    )
                )

            continue

        target_values[rule.target_field] = (
            typed_value
        )

        issues.extend(
            _validate_constraints(
                rule=rule,
                value=typed_value,
            )
        )

    return TypedRecordResult(
        schema_configuration_version_id=(
            config.schema_configuration_version_id
        ),
        source_record_number=source_record_number,
        source_line=source_line,
        original_record=record,
        target_values=target_values,
        accepted=not issues,
        errors=tuple(issues),
    )
