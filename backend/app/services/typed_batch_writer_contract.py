"""Week 10 typed batch-writer integration contract.

The contract is intentionally database-independent so typed batch
persistence can be developed without inventing the Week 10 physical
target schema or typed-mapping implementation.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable
from uuid import UUID


@dataclass(frozen=True, slots=True)
class TypedBatchRecord:
    """One accepted typed record ready for target persistence."""

    source_record_number: int
    source_line: int | None
    values: Mapping[str, Any]

    def __post_init__(self) -> None:
        if (
            type(self.source_record_number) is not int
            or self.source_record_number < 1
        ):
            raise ValueError(
                "source_record_number must be a positive integer"
            )

        if (
            self.source_line is not None
            and (
                type(self.source_line) is not int
                or self.source_line < 1
            )
        ):
            raise ValueError(
                "source_line must be a positive integer or None"
            )

        if not isinstance(self.values, Mapping):
            raise TypeError(
                "values must be a mapping of typed target fields"
            )


@dataclass(frozen=True, slots=True)
class TypedBatchStageResult:
    """Result of staging typed records inside the current transaction."""

    staged_records: int

    def __post_init__(self) -> None:
        if (
            type(self.staged_records) is not int
            or self.staged_records < 0
        ):
            raise ValueError(
                "staged_records must be a non-negative integer"
            )


@runtime_checkable
class TypedBatchWriter(Protocol):
    """Stage typed target records without owning the transaction commit."""

    def stage_batch(
        self,
        *,
        job_id: UUID,
        batch_number: int,
        target_profile_version_id: UUID,
        records: Sequence[TypedBatchRecord],
    ) -> TypedBatchStageResult:
        """
        Stage one typed batch for persistence.

        Implementations must not commit the database transaction or
        advance ingestion checkpoints. The surrounding batch persistence
        service owns commit, rollback, counters and checkpoint updates.
        """
        ...
