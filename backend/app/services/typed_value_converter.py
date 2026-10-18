"""Controlled Week 10 target-value conversion."""

import math
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from app.services.typed_reason_codes import (
    TypedReasonCode,
)

TargetType = Literal[
    "string",
    "integer",
    "decimal",
    "float",
    "boolean",
    "date",
    "timestamp",
]

CaseNormalisation = Literal[
    "lower",
    "upper",
    "casefold",
]


@dataclass(frozen=True, slots=True)
class TypedConversionResult:
    """Result of converting one source value."""

    success: bool
    value: Any
    reason_code: TypedReasonCode | None = None
    message: str | None = None


def _failed(
    *,
    value: Any,
    reason_code: TypedReasonCode,
    message: str,
) -> TypedConversionResult:
    return TypedConversionResult(
        success=False,
        value=value,
        reason_code=reason_code,
        message=message,
    )


def _normalise_string_input(
    value: Any,
    *,
    trim_whitespace: bool,
    blank_to_null: bool,
) -> Any:
    if not isinstance(value, str):
        return value

    if trim_whitespace:
        value = value.strip()

    if blank_to_null and value == "":
        return None

    return value


def _normalise_case(
    value: str,
    case_normalisation: CaseNormalisation | None,
) -> str:
    if case_normalisation is None:
        return value

    if case_normalisation == "lower":
        return value.lower()

    if case_normalisation == "upper":
        return value.upper()

    if case_normalisation == "casefold":
        return value.casefold()

    raise ValueError(
        "Unsupported case normalisation"
    )


def convert_typed_value(
    value: Any,
    *,
    target_type: TargetType,
    trim_whitespace: bool = True,
    blank_to_null: bool = True,
    case_normalisation: CaseNormalisation | None = None,
) -> TypedConversionResult:
    """
    Convert one source value into a PostgreSQL-compatible Python value.

    Nullability and target constraints are validated separately.
    """

    value = _normalise_string_input(
        value,
        trim_whitespace=trim_whitespace,
        blank_to_null=blank_to_null,
    )

    if value is None:
        return TypedConversionResult(
            success=True,
            value=None,
        )

    if target_type == "string":
        result = _normalise_case(
            str(value),
            case_normalisation,
        )

        return TypedConversionResult(
            success=True,
            value=result,
        )

    if target_type == "integer":
        if isinstance(value, bool):
            return _failed(
                value=value,
                reason_code="INVALID_INTEGER",
                message="Value must be an integer",
            )

        try:
            if (
                isinstance(value, float)
                and (
                    not math.isfinite(value)
                    or not value.is_integer()
                )
            ):
                raise ValueError

            result = int(value)
        except (TypeError, ValueError, OverflowError):
            return _failed(
                value=value,
                reason_code="INVALID_INTEGER",
                message="Value must be an integer",
            )

        return TypedConversionResult(
            success=True,
            value=result,
        )

    if target_type == "decimal":
        if isinstance(value, bool):
            return _failed(
                value=value,
                reason_code="INVALID_DECIMAL",
                message="Value must be a decimal number",
            )

        try:
            result = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            return _failed(
                value=value,
                reason_code="INVALID_DECIMAL",
                message="Value must be a decimal number",
            )

        if not result.is_finite():
            return _failed(
                value=value,
                reason_code="INVALID_DECIMAL",
                message="Value must be a finite decimal number",
            )

        return TypedConversionResult(
            success=True,
            value=result,
        )

    if target_type == "float":
        if isinstance(value, bool):
            return _failed(
                value=value,
                reason_code="INVALID_DECIMAL",
                message="Value must be a decimal number",
            )

        try:
            result = float(value)
        except (TypeError, ValueError, OverflowError):
            return _failed(
                value=value,
                reason_code="INVALID_DECIMAL",
                message="Value must be a decimal number",
            )

        if not math.isfinite(result):
            return _failed(
                value=value,
                reason_code="INVALID_DECIMAL",
                message="Value must be a finite decimal number",
            )

        return TypedConversionResult(
            success=True,
            value=result,
        )

    if target_type == "boolean":
        if isinstance(value, bool):
            return TypedConversionResult(
                success=True,
                value=value,
            )

        if isinstance(value, str):
            cleaned = value.strip().lower()

            if cleaned in {
                "true",
                "1",
                "yes",
            }:
                return TypedConversionResult(
                    success=True,
                    value=True,
                )

            if cleaned in {
                "false",
                "0",
                "no",
            }:
                return TypedConversionResult(
                    success=True,
                    value=False,
                )

        return _failed(
            value=value,
            reason_code="INVALID_BOOLEAN",
            message="Value must be a boolean",
        )

    if target_type == "date":
        if (
            isinstance(value, date)
            and not isinstance(value, datetime)
        ):
            return TypedConversionResult(
                success=True,
                value=value,
            )

        if isinstance(value, str):
            try:
                result = date.fromisoformat(value)
            except ValueError:
                result = None

            if result is not None:
                return TypedConversionResult(
                    success=True,
                    value=result,
                )

        return _failed(
            value=value,
            reason_code="INVALID_DATE",
            message="Value must be an ISO date",
        )

    if target_type == "timestamp":
        if isinstance(value, datetime):
            return TypedConversionResult(
                success=True,
                value=value,
            )

        if isinstance(value, str):
            candidate = value

            if candidate.endswith("Z"):
                candidate = (
                    candidate[:-1] + "+00:00"
                )

            try:
                result = datetime.fromisoformat(
                    candidate
                )
            except ValueError:
                result = None

            if result is not None:
                return TypedConversionResult(
                    success=True,
                    value=result,
                )

        return _failed(
            value=value,
            reason_code="INVALID_DATE",
            message="Value must be an ISO timestamp",
        )

    raise ValueError(
        f"Unsupported target type: {target_type}"
    )
