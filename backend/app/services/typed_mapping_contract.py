"""Week 10 typed mapping and validation result contract."""

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from typing import Any
from uuid import UUID


def _require_positive_integer(
    name: str,
    value: int,
) -> None:
    if type(value) is not int or value < 1:
        raise ValueError(
            f"{name} must be a positive integer"
        )


def _require_optional_positive_integer(
    name: str,
    value: int | None,
) -> None:
    if value is not None:
        _require_positive_integer(
            name,
            value,
        )


def _require_optional_field_name(
    name: str,
    value: str | None,
) -> None:
    if value is not None and (
        not isinstance(value, str)
        or not value.strip()
    ):
        raise ValueError(
            f"{name} must be a non-empty string"
        )


@dataclass(frozen=True, slots=True)
class TypedValidationIssue:
    """One safe validation issue for a typed target record."""

    source_field: str | None
    target_field: str | None
    reason_code: str
    message: str
    value_preview: str | None = None

    def __post_init__(self) -> None:
        _require_optional_field_name(
            "source_field",
            self.source_field,
        )
        _require_optional_field_name(
            "target_field",
            self.target_field,
        )

        if (
            not isinstance(self.reason_code, str)
            or not self.reason_code.strip()
        ):
            raise ValueError(
                "reason_code must be a non-empty string"
            )

        if (
            not isinstance(self.message, str)
            or not self.message.strip()
        ):
            raise ValueError(
                "message must be a non-empty string"
            )


@dataclass(frozen=True, slots=True)
class TypedRecordResult:
    """
    Stable output from Ravi's typed mapping and validation engine.

    It preserves the original source record while separately carrying
    mapped typed target values and deterministic rejection details.
    """

    schema_configuration_version_id: UUID
    source_record_number: int
    source_line: int | None
    original_record: Mapping[str, Any]
    target_values: Mapping[str, Any]
    accepted: bool
    errors: tuple[TypedValidationIssue, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(
            self.schema_configuration_version_id,
            UUID,
        ):
            raise TypeError(
                "schema_configuration_version_id must be a UUID"
            )

        _require_positive_integer(
            "source_record_number",
            self.source_record_number,
        )
        _require_optional_positive_integer(
            "source_line",
            self.source_line,
        )

        if not isinstance(
            self.original_record,
            Mapping,
        ):
            raise TypeError(
                "original_record must be a mapping"
            )

        if not isinstance(
            self.target_values,
            Mapping,
        ):
            raise TypeError(
                "target_values must be a mapping"
            )

        if type(self.accepted) is not bool:
            raise TypeError(
                "accepted must be a boolean"
            )

        errors = tuple(self.errors)

        if not all(
            isinstance(error, TypedValidationIssue)
            for error in errors
        ):
            raise TypeError(
                "errors must contain TypedValidationIssue values"
            )

        if self.accepted and errors:
            raise ValueError(
                "accepted records cannot contain validation errors"
            )

        if not self.accepted and not errors:
            raise ValueError(
                "rejected records must contain validation errors"
            )

        object.__setattr__(
            self,
            "original_record",
            deepcopy(dict(self.original_record)),
        )
        object.__setattr__(
            self,
            "target_values",
            deepcopy(dict(self.target_values)),
        )
        object.__setattr__(
            self,
            "errors",
            errors,
        )

    @property
    def validation_outcome(self) -> str:
        """Return the stable validation outcome label."""

        return (
            "accepted"
            if self.accepted
            else "rejected"
        )
