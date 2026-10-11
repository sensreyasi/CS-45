"""Week 10 typed batch-writer integration contract.

The contract is database-independent so typed persistence can be developed
without inventing the physical target schema or mapping implementation.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable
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


@dataclass(frozen=True, slots=True)
class TypedBatchRecord:
    """One accepted typed record ready for target persistence."""

    source_record_number: int
    source_line: int | None
    values: Mapping[str, Any]

    def __post_init__(self) -> None:
        _require_positive_integer(
            "source_record_number",
            self.source_record_number,
        )
        _require_optional_positive_integer(
            "source_line",
            self.source_line,
        )

        if not isinstance(
            self.values,
            Mapping,
        ):
            raise TypeError(
                "values must be a mapping of typed target fields"
            )


@dataclass(frozen=True, slots=True)
class RejectedBatchRecord:
    """One rejected source record and its validation reasons."""

    source_record_number: int
    source_line: int | None
    record_data: Mapping[str, Any]
    errors: Sequence[Mapping[str, Any]]

    def __post_init__(self) -> None:
        _require_positive_integer(
            "source_record_number",
            self.source_record_number,
        )
        _require_optional_positive_integer(
            "source_line",
            self.source_line,
        )

        if not isinstance(
            self.record_data,
            Mapping,
        ):
            raise TypeError(
                "record_data must be a mapping"
            )

        if (
            isinstance(
                self.errors,
                (str, bytes),
            )
            or not isinstance(
                self.errors,
                Sequence,
            )
            or not self.errors
        ):
            raise ValueError(
                "errors must contain at least one validation error"
            )

        if not all(
            isinstance(error, Mapping)
            for error in self.errors
        ):
            raise TypeError(
                "each validation error must be a mapping"
            )


@dataclass(frozen=True, slots=True)
class TypedBatchStageResult:
    """Counts staged inside the surrounding batch transaction."""

    staged_typed_records: int
    staged_rejected_records: int

    def __post_init__(self) -> None:
        for name, value in (
            (
                "staged_typed_records",
                self.staged_typed_records,
            ),
            (
                "staged_rejected_records",
                self.staged_rejected_records,
            ),
        ):
            if (
                type(value) is not int
                or value < 0
            ):
                raise ValueError(
                    f"{name} must be a non-negative integer"
                )

    @property
    def staged_records(self) -> int:
        """Return the total number of staged records."""

        return (
            self.staged_typed_records
            + self.staged_rejected_records
        )


@runtime_checkable
class TypedBatchWriter(Protocol):
    """Stage one complete typed/rejected ingestion batch."""

    def stage_batch(
        self,
        *,
        job_id: UUID,
        batch_number: int,
        schema_configuration_version_id: UUID,
        target_profile_version_id: UUID,
        accepted_records: Sequence[TypedBatchRecord],
        rejected_records: Sequence[RejectedBatchRecord],
    ) -> TypedBatchStageResult:
        """
        Stage one batch without committing the transaction.

        The surrounding persistence service owns commit, rollback,
        counter reconciliation and checkpoint advancement.
        """
        ...
