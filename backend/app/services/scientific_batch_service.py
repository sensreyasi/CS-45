"""Stage complete scientific batches in one database transaction."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.database_models import (
    IngestionJob,
    JobCheckpoint,
    ValidationError,
)
from app.services.scientific_target_repository import (
    ScientificTargetIntegrityError,
    ScientificTargetRepository,
)
from app.services.skipped_record_service import (
    SkippedBatchRecord,
    stage_skipped_records,
)
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)


class ScientificBatchAlreadyCommittedError(ValueError):
    """A checkpoint already exists for this batch."""


def stage_scientific_batch(
    session: Session,
    *,
    job_id: UUID | str,
    batch_number: int,
    schema_configuration_version_id: UUID | str,
    target_profile_version_id: UUID | str,
    last_record_index: int,
    last_source_line: int | None,
    accepted_records: Sequence[TypedBatchRecord],
    rejected_records: Sequence[RejectedBatchRecord],
    skipped_records: Sequence[SkippedBatchRecord],
) -> JobCheckpoint:
    """Stage rows, cumulative counters and checkpoint together.

    The caller owns the outer transaction and must commit before publishing
    progress or acknowledging the batch. A savepoint rolls back this batch
    if any staging operation fails. This function never commits.
    """
    for name, value in (
        ("batch_number", batch_number),
        ("last_record_index", last_record_index),
    ):
        if type(value) is not int or value < 1:
            raise ValueError(f"{name} must be positive")

    if last_source_line is not None and (
        type(last_source_line) is not int or last_source_line < 1
    ):
        raise ValueError("last_source_line must be positive")

    groups = (accepted_records, rejected_records, skipped_records)
    numbers = [
        record.source_record_number
        for group in groups
        for record in group
    ]
    if not numbers:
        raise ValueError("A batch must contain source records")
    if len(numbers) != len(set(numbers)):
        raise ValueError(
            "Accepted, rejected and skipped records must be disjoint"
        )

    source_lines = [
        record.source_line
        for group in groups
        for record in group
        if record.source_line is not None
    ]
    if source_lines and (
        last_source_line is None or max(source_lines) > last_source_line
    ):
        raise ValueError("Checkpoint source line precedes batch records")

    job_key = str(UUID(str(job_id)))
    schema_key = str(UUID(str(schema_configuration_version_id)))
    profile_key = str(UUID(str(target_profile_version_id)))

    with session.begin_nested():
        job = session.scalar(
            select(IngestionJob)
            .where(IngestionJob.job_id == job_key)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if job is None:
            raise ScientificTargetIntegrityError("Job is unavailable")

        if (
            job.schema_configuration_version_id != schema_key
            or job.target_profile_version_id != profile_key
        ):
            raise ScientificTargetIntegrityError(
                "Batch versions do not match pinned job versions"
            )

        existing = session.scalar(
            select(JobCheckpoint).where(
                JobCheckpoint.job_id == job_key,
                JobCheckpoint.batch_number == batch_number,
            )
        )
        if existing is not None:
            raise ScientificBatchAlreadyCommittedError(
                "Batch already has a checkpoint; do not count it twice"
            )

        previous = session.scalar(
            select(JobCheckpoint)
            .where(JobCheckpoint.job_id == job_key)
            .order_by(JobCheckpoint.batch_number.desc())
            .limit(1)
        )
        previous_batch = previous.batch_number if previous else 0
        previous_index = previous.last_record_index if previous else 0

        if batch_number != previous_batch + 1:
            raise ScientificTargetIntegrityError(
                "Batches must follow the latest checkpoint sequentially"
            )
        if sorted(numbers) != list(
            range(previous_index + 1, last_record_index + 1)
        ):
            raise ScientificTargetIntegrityError(
                "Batch must cover every source record since the checkpoint"
            )

        for name in (
            "processed_records",
            "accepted_records",
            "rejected_records",
            "skipped_records",
            "error_count",
        ):
            expected = getattr(previous, name) if previous else 0
            if getattr(job, name) != expected:
                raise ScientificTargetIntegrityError(
                    "Job counters do not match the latest checkpoint"
                )

        if job.current_batch != previous_batch:
            raise ScientificTargetIntegrityError(
                "Job batch number does not match the latest checkpoint"
            )

        arguments = {
            "job_id": UUID(job_key),
            "batch_number": batch_number,
            "schema_configuration_version_id": UUID(schema_key),
            "target_profile_version_id": UUID(profile_key),
        }
        repository = ScientificTargetRepository(session)
        repository.stage_typed_records(
            **arguments,
            records=accepted_records,
        )
        repository.stage_rejected_records(
            **arguments,
            records=rejected_records,
        )
        stage_skipped_records(
            session,
            **arguments,
            records=skipped_records,
        )

        new_errors = session.scalar(
            select(func.count())
            .select_from(ValidationError)
            .where(
                ValidationError.job_id == job_key,
                ValidationError.record_index.in_(
                    [
                        record.source_record_number
                        for record in rejected_records
                    ]
                ),
            )
        )

        job.accepted_records += len(accepted_records)
        job.rejected_records += len(rejected_records)
        job.skipped_records += len(skipped_records)
        job.processed_records += len(numbers)
        job.error_count += int(new_errors or 0)
        job.current_batch = batch_number

        if job.processed_records != (
            job.accepted_records
            + job.rejected_records
            + job.skipped_records
        ):
            raise ScientificTargetIntegrityError(
                "Source record counters do not reconcile"
            )

        checkpoint = JobCheckpoint(
            job_id=job_key,
            batch_number=batch_number,
            last_record_index=last_record_index,
            last_source_line=last_source_line,
            processed_records=job.processed_records,
            accepted_records=job.accepted_records,
            rejected_records=job.rejected_records,
            skipped_records=job.skipped_records,
            error_count=job.error_count,
        )
        session.add(checkpoint)
        session.flush()

    return checkpoint
