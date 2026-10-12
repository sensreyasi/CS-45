"""Week 10 transactional coordination for typed ingestion batches.

This service owns the transaction boundary while persistence details remain
behind typed-record and progress-staging interfaces.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from app.services.batch_count_reconciliation import (
    reconcile_batch_counts,
)
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
    TypedBatchStageResult,
    TypedBatchWriter,
)


class TransactionSession(Protocol):
    """Minimal transaction operations required from a database session."""

    def flush(self) -> None:
        """Flush staged database changes."""
        ...

    def commit(self) -> None:
        """Commit the complete batch transaction."""
        ...

    def rollback(self) -> None:
        """Roll back every staged change in the batch."""
        ...


@dataclass(frozen=True, slots=True)
class BatchProgress:
    """Counts and checkpoint boundary for one completed batch."""

    batch_number: int
    last_record_index: int
    last_source_line: int | None
    processed_records: int
    accepted_records: int
    rejected_records: int
    typed_inserted_records: int


class BatchProgressStager(Protocol):
    """Stage counters and checkpoint data without committing."""

    def stage_progress(
        self,
        *,
        job_id: UUID,
        progress: BatchProgress,
    ) -> None:
        """Stage job counters and checkpoint for the current transaction."""
        ...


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


def commit_typed_batch_transaction(
    *,
    database_session: TransactionSession,
    typed_batch_writer: TypedBatchWriter,
    progress_stager: BatchProgressStager,
    job_id: UUID,
    batch_number: int,
    schema_configuration_version_id: UUID,
    target_profile_version_id: UUID,
    last_record_index: int,
    last_source_line: int | None,
    accepted_records: Sequence[TypedBatchRecord],
    rejected_records: Sequence[RejectedBatchRecord],
) -> TypedBatchStageResult:
    """Stage and atomically commit one complete typed ingestion batch."""

    _require_positive_integer(
        "batch_number",
        batch_number,
    )
    _require_positive_integer(
        "last_record_index",
        last_record_index,
    )
    _require_optional_positive_integer(
        "last_source_line",
        last_source_line,
    )

    if (
        not accepted_records
        and not rejected_records
    ):
        raise ValueError(
            "A transactional batch must contain at least one record"
        )

    try:
        stage_result = typed_batch_writer.stage_batch(
            job_id=job_id,
            batch_number=batch_number,
            schema_configuration_version_id=(
                schema_configuration_version_id
            ),
            target_profile_version_id=(
                target_profile_version_id
            ),
            accepted_records=accepted_records,
            rejected_records=rejected_records,
        )

        accepted_count = len(
            accepted_records
        )
        rejected_count = len(
            rejected_records
        )
        processed_count = (
            accepted_count
            + rejected_count
        )

        count_summary = reconcile_batch_counts(
            processed_records=processed_count,
            accepted_records=accepted_count,
            rejected_records=rejected_count,
            typed_inserted_records=(
                stage_result.staged_typed_records
            ),
        )

        progress_stager.stage_progress(
            job_id=job_id,
            progress=BatchProgress(
                batch_number=batch_number,
                last_record_index=(
                    last_record_index
                ),
                last_source_line=(
                    last_source_line
                ),
                processed_records=(
                    count_summary.processed_records
                ),
                accepted_records=(
                    count_summary.accepted_records
                ),
                rejected_records=(
                    count_summary.rejected_records
                ),
                typed_inserted_records=(
                    count_summary.typed_inserted_records
                ),
            ),
        )

        database_session.flush()
        database_session.commit()

        return stage_result

    except Exception:
        database_session.rollback()
        raise
