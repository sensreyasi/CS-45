"""Week 10 bounded typed batch-insert service.

This layer stages one ingestion batch through a repository boundary.
It deliberately does not own transaction commit or checkpoint updates.
"""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
    TypedBatchStageResult,
)


class TypedBatchInsertError(RuntimeError):
    """Raised when repository staging does not match the requested batch."""


class TypedTargetBatchRepository(Protocol):
    """Repository boundary for one bounded typed ingestion batch."""

    def stage_typed_records(
        self,
        *,
        job_id: UUID,
        batch_number: int,
        schema_configuration_version_id: UUID,
        target_profile_version_id: UUID,
        records: Sequence[TypedBatchRecord],
    ) -> int:
        """Stage accepted typed target records and return the staged count."""
        ...

    def stage_rejected_records(
        self,
        *,
        job_id: UUID,
        batch_number: int,
        schema_configuration_version_id: UUID,
        target_profile_version_id: UUID,
        records: Sequence[RejectedBatchRecord],
    ) -> int:
        """Stage rejected source records and return the staged count."""
        ...


def _require_positive_batch_number(
    batch_number: int,
) -> None:
    if (
        type(batch_number) is not int
        or batch_number < 1
    ):
        raise ValueError(
            "batch_number must be a positive integer"
        )


def _require_expected_count(
    *,
    record_kind: str,
    staged_count: int,
    expected_count: int,
) -> None:
    if (
        type(staged_count) is not int
        or staged_count < 0
    ):
        raise TypedBatchInsertError(
            f"{record_kind} repository returned an invalid staged count"
        )

    if staged_count != expected_count:
        raise TypedBatchInsertError(
            f"{record_kind} staged count does not match the batch"
        )


class RepositoryTypedBatchWriter:
    """Stage bounded typed and rejected records through one repository."""

    def __init__(
        self,
        repository: TypedTargetBatchRepository,
    ) -> None:
        self._repository = repository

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
        Stage one bounded batch without committing it.

        The same lineage identifiers are supplied to both accepted and
        rejected persistence paths. Transaction commit, rollback, counters
        and checkpoint advancement remain the caller's responsibility.
        """

        _require_positive_batch_number(
            batch_number
        )

        if (
            not accepted_records
            and not rejected_records
        ):
            raise ValueError(
                "A typed batch must contain at least one record"
            )

        staged_typed = 0

        if accepted_records:
            staged_typed = (
                self._repository.stage_typed_records(
                    job_id=job_id,
                    batch_number=batch_number,
                    schema_configuration_version_id=(
                        schema_configuration_version_id
                    ),
                    target_profile_version_id=(
                        target_profile_version_id
                    ),
                    records=accepted_records,
                )
            )

            _require_expected_count(
                record_kind="typed records",
                staged_count=staged_typed,
                expected_count=len(
                    accepted_records
                ),
            )

        staged_rejected = 0

        if rejected_records:
            staged_rejected = (
                self._repository.stage_rejected_records(
                    job_id=job_id,
                    batch_number=batch_number,
                    schema_configuration_version_id=(
                        schema_configuration_version_id
                    ),
                    target_profile_version_id=(
                        target_profile_version_id
                    ),
                    records=rejected_records,
                )
            )

            _require_expected_count(
                record_kind="rejected records",
                staged_count=staged_rejected,
                expected_count=len(
                    rejected_records
                ),
            )

        return TypedBatchStageResult(
            staged_typed_records=(
                staged_typed
            ),
            staged_rejected_records=(
                staged_rejected
            ),
        )
