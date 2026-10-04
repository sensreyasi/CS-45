import math
from collections.abc import Callable, Iterable, Mapping
from copy import deepcopy
from typing import Any

from app.schemas.validation_config import (
    ValidationConfig,
    ValidationErrorDetail,
    default_scientific_validation_config,
)

MAX_VALUE_PREVIEW_LENGTH = 200

SENSITIVE_FIELD_NAMES = {
    "password",
    "secret",
    "token",
    "api_key",
    "authorization",
}

REQUIRED_COLUMNS = (
    "variant_id",
    "chromosome",
    "position",
    "p_value",
)


class CSVValidationError(ValueError):
    """Raised when the CSV structure fails validation."""


def validate_required_columns(
    columns: Iterable[str],
    config: ValidationConfig | None = None,
) -> None:
    """Reject input that does not contain configured required columns."""

    required_columns = (
        config.required_columns
        if config is not None
        else list(REQUIRED_COLUMNS)
    )

    available_columns = set(columns)

    missing_columns = [
        column
        for column in required_columns
        if column not in available_columns
    ]

    if missing_columns:
        missing = ", ".join(missing_columns)

        raise CSVValidationError(
            f"CSV is missing required columns: {missing}"
        )


def _legacy_validate_record(
    record: Mapping[str, Any],
) -> list[str]:
    """
    Preserve the original Week 5 validation behaviour.

    This keeps existing callers and regression tests working.
    """

    errors: list[str] = []

    variant_id = str(
        record.get("variant_id") or ""
    ).strip()

    chromosome = str(
        record.get("chromosome") or ""
    ).strip()

    position_value = str(
        record.get("position") or ""
    ).strip()

    p_value_text = str(
        record.get("p_value") or ""
    ).strip()

    if not variant_id:
        errors.append(
            "variant_id is required"
        )

    if not chromosome:
        errors.append(
            "chromosome is required"
        )

    if not position_value:
        errors.append(
            "position is required"
        )

    else:
        try:
            position = int(
                position_value
            )

        except (ValueError, TypeError):
            errors.append(
                "position must be integer"
            )

        else:
            if position <= 0:
                errors.append(
                    "position must be greater than 0"
                )

    if not p_value_text:
        errors.append(
            "p_value is required"
        )

    else:
        try:
            p_value = float(
                p_value_text
            )

        except (ValueError, TypeError):
            errors.append(
                "p_value must be numeric"
            )

        else:
            if (
                not math.isfinite(p_value)
                or not 0 <= p_value <= 1
            ):
                errors.append(
                    "p_value must be between 0 and 1"
                )

    return errors


def _create_value_preview(
    field_path: str,
    value: Any,
) -> str | None:
    """Create a bounded and redacted invalid-value preview."""

    if value is None:
        return None

    normalised_path = field_path.strip().lower()

    if any(
        sensitive_name in normalised_path
        for sensitive_name in SENSITIVE_FIELD_NAMES
    ):
        return "[REDACTED]"

    preview = str(value).strip()

    if not preview:
        return None

    if len(preview) > MAX_VALUE_PREVIEW_LENGTH:
        return (
            preview[: MAX_VALUE_PREVIEW_LENGTH - 3]
            + "..."
        )

    return preview


def _make_error(
    field_path: str,
    reason_code: str,
    message: str,
    value: Any = None,
) -> dict[str, Any]:
    """Create one standard structured validation error."""

    return ValidationErrorDetail(
        field_path=field_path,
        reason_code=reason_code,
        message=message,
        value_preview=_create_value_preview(
            field_path=field_path,
            value=value,
        ),
    ).model_dump()


def _get_field_value(
    record: Mapping[str, Any],
    field_path: str,
) -> tuple[bool, Any]:
    """
    Retrieve a field using dot notation.

    Example:
        variant.position
        gene.score
    """

    current: Any = record

    for part in field_path.split("."):
        if not isinstance(
            current,
            Mapping,
        ):
            return False, None

        if part not in current:
            return False, None

        current = current[part]

    return True, current


def _set_field_value(
    record: dict[str, Any],
    field_path: str,
    value: Any,
) -> None:
    """Set an existing nested value using dot notation."""

    parts = field_path.split(".")
    current: dict[str, Any] = record

    for part in parts[:-1]:
        nested = current.get(part)

        if not isinstance(
            nested,
            dict,
        ):
            return

        current = nested

    current[parts[-1]] = value


def _normalise_scalar(
    value: Any,
    config: ValidationConfig,
) -> Any:
    """Apply simple whitespace and blank-value transformations."""

    if isinstance(value, str):
        if config.transformations.trim_whitespace:
            value = value.strip()

        if (
            config.transformations.blank_to_null
            and value == ""
        ):
            return None

    return value


def transform_record(
    record: Mapping[str, Any],
    config: ValidationConfig,
) -> dict[str, Any]:
    """
    Apply safe configured record transformations.

    The original input record is not modified.
    """

    transformed: dict[str, Any] = deepcopy(
        dict(record)
    )

    for old_name, new_name in (
        config.transformations.rename_columns.items()
    ):
        if (
            old_name in transformed
            and new_name not in transformed
        ):
            transformed[new_name] = (
                transformed.pop(old_name)
            )

    for key, value in list(
        transformed.items()
    ):
        transformed[key] = (
            _normalise_scalar(
                value,
                config,
            )
        )

    return transformed


def _cast_value(
    value: Any,
    expected_type: str,
) -> tuple[bool, Any]:
    """Attempt to cast a value to a configured data type."""

    try:
        if expected_type == "string":
            return True, str(value)

        if expected_type == "integer":
            if isinstance(value, bool):
                return False, value

            if isinstance(value, float) and (
                not math.isfinite(value)
                or not value.is_integer()
            ):
                return False, value

            return True, int(value)

        if expected_type == "float":
            if isinstance(value, bool):
                return False, value

            result = float(value)

            if not math.isfinite(result):
                return False, value

            return True, result

        if expected_type == "boolean":
            if isinstance(value, bool):
                return True, value

            if isinstance(value, str):
                cleaned = (
                    value.strip().lower()
                )

                if cleaned in {
                    "true",
                    "1",
                    "yes",
                }:
                    return True, True

                if cleaned in {
                    "false",
                    "0",
                    "no",
                }:
                    return True, False

            return False, value

    except (
        ValueError,
        TypeError,
    ):
        return False, value

    return False, value

def _value_matches_type(
    value: Any,
    expected_type: str,
) -> bool:
    """Check a value's type without converting it."""

    if expected_type == "string":
        return isinstance(value, str)

    if expected_type == "integer":
        return (
            isinstance(value, int)
            and not isinstance(value, bool)
        )

    if expected_type == "float":
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(float(value))
        )

    if expected_type == "boolean":
        return isinstance(value, bool)

    return False

def validate_record_with_config(
    record: Mapping[str, Any],
    config: ValidationConfig,
) -> dict[str, Any]:
    """
    Transform and validate one format-neutral record.

    Returns the transformed record together with all applicable
    structured validation errors.
    """

    errors: list[dict[str, Any]] = []

    for source_name, target_name in (
        config.transformations.rename_columns.items()
    ):
        if (
            source_name != target_name
            and source_name in record
            and target_name in record
        ):
            errors.append(
                _make_error(
                    field_path=source_name,
                    reason_code=(
                        "FIELD_MAPPING_FAILED"
                    ),
                    message=(
                        "Source and target fields "
                        "are both present"
                    ),
                    value=record.get(source_name),
                )
            )

    if errors:
        return {
            "accepted": False,
            "record": deepcopy(dict(record)),
            "errors": errors,
        }

    try:
        transformed = transform_record(
            record,
            config,
        )
    except (TypeError, ValueError):
        return {
            "accepted": False,
            "record": deepcopy(dict(record)),
            "errors": [
                _make_error(
                    field_path="$",
                    reason_code=(
                        "TRANSFORMATION_FAILED"
                    ),
                    message=(
                        "Configured transformation failed"
                    ),
                )
            ],
        }

    if (
        config.reject_unexpected_columns
        and config.expected_columns
    ):
        expected_columns = set(
            config.expected_columns
        )

        for field_name in transformed:
            if field_name not in expected_columns:
                errors.append(
                    _make_error(
                        field_path=field_name,
                        reason_code=(
                            "UNEXPECTED_FIELD"
                        ),
                        message=(
                            "Field is not declared "
                            "by the schema configuration"
                        ),
                        value=transformed[field_name],
                    )
                )

    required_field_paths = set(
        config.required_columns
    )

    for field_path in required_field_paths:
        found, _ = _get_field_value(
            transformed,
            field_path,
        )

        if not found:
            errors.append(
                _make_error(
                    field_path=field_path,
                    reason_code=(
                        config.missing_required_reason_code
                    ),
                    message=(
                        "Required field is missing"
                    ),
                )
            )

    for field_path, rule in (
        config.rules.items()
    ):
        found, value = _get_field_value(
            transformed,
            field_path,
        )

        if not found:
            if (
                rule.required
                and field_path
                not in required_field_paths
            ):
                errors.append(
                    _make_error(
                        field_path=field_path,
                        reason_code=(
                        config.missing_required_reason_code
                    ),
                        message=(
                            "Required field is missing"
                        ),
                    )
                )

            continue

        value = _normalise_scalar(
            value,
            config,
        )

        _set_field_value(
            transformed,
            field_path,
            value,
        )

        if value is None:
            if rule.required and not rule.nullable:
                errors.append(
                    _make_error(
                        field_path=field_path,
                        reason_code="NULL_NOT_ALLOWED",
                        message=(
                            "Value may not be null"
                        ),
                        value=None,
                    )
                )

            continue

        cast_value = value

        if config.transformations.cast_types:
            cast_ok, cast_value = (
                _cast_value(
                    value,
                    rule.type,
                )
            )

            if not cast_ok:
                errors.append(
                    _make_error(
                        field_path=field_path,
                        reason_code="INVALID_TYPE",
                        message=(
                            f"Value must be of type "
                            f"{rule.type}"
                        ),
                        value=value,
                    )
                )

                continue

            _set_field_value(
                transformed,
                field_path,
                cast_value,
            )
        elif not _value_matches_type(
            value,
            rule.type,
        ):
            errors.append(
                _make_error(
                    field_path=field_path,
                    reason_code="INVALID_TYPE",
                    message=(
                        f"Value must be of type "
                        f"{rule.type}"
                    ),
                    value=value,
                )
            )

            continue

        if (
            rule.minimum is not None
            and isinstance(
                cast_value,
                (int, float),
            )
            and not isinstance(
                cast_value,
                bool,
            )
            and cast_value < rule.minimum
        ):
            errors.append(
                _make_error(
                    field_path=field_path,
                    reason_code="MINIMUM_VALUE",
                    message=(
                        "Value must be greater than "
                        f"or equal to {rule.minimum}"
                    ),
                    value=value,
                )
            )

        if (
            rule.maximum is not None
            and isinstance(
                cast_value,
                (int, float),
            )
            and not isinstance(
                cast_value,
                bool,
            )
            and cast_value > rule.maximum
        ):
            errors.append(
                _make_error(
                    field_path=field_path,
                    reason_code="MAXIMUM_VALUE",
                    message=(
                        "Value must be less than "
                        f"or equal to {rule.maximum}"
                    ),
                    value=value,
                )
            )

    return {
        "accepted": len(errors) == 0,
        "record": transformed,
        "errors": errors,
    }


def validate_record(
    record: Mapping[str, Any],
    config: ValidationConfig | None = None,
) -> list[str] | list[dict[str, Any]]:
    """
    Validate one record.

    Backward compatibility:
        validate_record(record)
        returns the original list[str].

    Week 6 configurable interface:
        validate_record(record, config)
        returns structured validation errors.
    """

    if config is None:
        return _legacy_validate_record(
            record
        )

    result = validate_record_with_config(
        record,
        config,
    )

    return result["errors"]


def default_validation_config() -> ValidationConfig:
    """Expose the existing scientific rules as configuration."""

    return (
        default_scientific_validation_config()
    )


def build_validator(
    config: ValidationConfig,
) -> Callable[
    [
        dict[str, Any],
        dict[str, Any] | None,
    ],
    dict[str, Any],
]:
    """
    Build a validator compatible with the format-neutral file processor.

    Returns both the transformed record and structured validation errors.
    """

    def _validator(
        payload: dict[str, Any],
        validation_config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        effective_config = config

        if validation_config is not None:
            effective_config = (
                ValidationConfig.model_validate(
                    validation_config
                )
            )

        return validate_record_with_config(
            payload,
            effective_config,
        )

    return _validator