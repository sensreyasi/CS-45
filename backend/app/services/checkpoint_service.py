from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.database_models import (
    IngestionJob,
    JobCheckpoint,
)


VALID_JOB_STATUSES = {
    "received",
    "queued",
    "running",
    "processing",
    "completed",
    "completed_with_errors",
    "failed",
}


def _normalise_job_id(job_id: str) -> str:
    """Validate and normalise an ingestion-job UUID."""

    try:
        return str(UUID(str(job_id)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError("job_id must be a valid UUID") from exc


def _get_job(
    database_session: Session,
    job_id: str,
) -> IngestionJob:
    """Return an existing job or raise a clear error."""

    normalised_job_id = _normalise_job_id(job_id)

    ingestion_job = database_session.get(
        IngestionJob,
        normalised_job_id,
    )

    if ingestion_job is None:
        raise ValueError(
            f"Ingestion job {normalised_job_id} does not exist"
        )

    return ingestion_job


def _validate_non_negative_integer(
    name: str,
    value: int,
) -> None:
    """Validate one cumulative count."""

    if type(value) is not int or value < 0:
        raise ValueError(
            f"{name} must be a non-negative integer"
        )


def _validate_processing_counts(
    processed_records: int,
    accepted_records: int,
    rejected_records: int,
    error_count: int,
) -> None:
    """Validate the shared job and checkpoint count rules."""

    values = {
        "processed_records": processed_records,
        "accepted_records": accepted_records,
        "rejected_records": rejected_records,
        "error_count": error_count,
    }

    for name, value in values.items():
        _validate_non_negative_integer(name, value)

    if accepted_records + rejected_records != processed_records:
        raise ValueError(
            "accepted_records plus rejected_records must "
            "equal processed_records"
        )

    if error_count < rejected_records:
        raise ValueError(
            "error_count cannot be less than rejected_records"
        )


def _commit_and_refresh(
    database_session: Session,
    database_object,
):
    """Commit one object and roll back if persistence fails."""

    try:
        database_session.add(database_object)
        database_session.commit()
        database_session.refresh(database_object)
        return database_object
    except Exception:
        database_session.rollback()
        raise


def update_job_status(
    database_session: Session,
    job_id: str,
    status: str,
    error_message: str | None = None,
) -> IngestionJob:
    """Update a job using the agreed Week 6 status values."""

    cleaned_status = str(status).strip().lower()

    if cleaned_status not in VALID_JOB_STATUSES:
        raise ValueError(
            f"Unsupported ingestion status: {status}"
        )

    ingestion_job = _get_job(
        database_session,
        job_id,
    )

    current_time = datetime.now(timezone.utc)

    ingestion_job.status = cleaned_status

    if cleaned_status in {"running", "processing"}:
        if ingestion_job.started_at is None:
            ingestion_job.started_at = current_time

        ingestion_job.completed_at = None
        ingestion_job.error_message = None

    elif cleaned_status in {
        "completed",
        "completed_with_errors",
    }:
        ingestion_job.completed_at = current_time
        ingestion_job.error_message = None

    elif cleaned_status == "failed":
        cleaned_error = str(error_message or "").strip()

        if not cleaned_error:
            raise ValueError(
                "A failed job requires an error_message"
            )

        ingestion_job.completed_at = current_time
        ingestion_job.error_message = cleaned_error

    else:
        ingestion_job.completed_at = None
        ingestion_job.error_message = None

    return _commit_and_refresh(
        database_session,
        ingestion_job,
    )


def update_job_progress(
    database_session: Session,
    job_id: str,
    processed_records: int,
    accepted_records: int,
    rejected_records: int,
    error_count: int,
    current_batch: int,
) -> IngestionJob:
    """Update cumulative progress reported by the worker."""

    _validate_processing_counts(
        processed_records=processed_records,
        accepted_records=accepted_records,
        rejected_records=rejected_records,
        error_count=error_count,
    )

    _validate_non_negative_integer(
        "current_batch",
        current_batch,
    )

    ingestion_job = _get_job(
        database_session,
        job_id,
    )

    ingestion_job.processed_records = processed_records
    ingestion_job.accepted_records = accepted_records
    ingestion_job.rejected_records = rejected_records
    ingestion_job.error_count = error_count
    ingestion_job.current_batch = current_batch

    return _commit_and_refresh(
        database_session,
        ingestion_job,
    )


def get_latest_checkpoint(
    database_session: Session,
    job_id: str,
) -> JobCheckpoint | None:
    """Return the last committed batch for an ingestion job."""

    ingestion_job = _get_job(
        database_session,
        job_id,
    )

    return database_session.scalar(
        select(JobCheckpoint)
        .where(
            JobCheckpoint.job_id
            == str(ingestion_job.job_id)
        )
        .order_by(
            JobCheckpoint.batch_number.desc()
        )
        .limit(1)
    )


def save_checkpoint(
    database_session: Session,
    job_id: str,
    batch_number: int,
    last_record_index: int,
    last_source_line: int | None,
    processed_records: int,
    accepted_records: int,
    rejected_records: int,
    error_count: int,
) -> JobCheckpoint:
    """
    Save one completed batch checkpoint.

    Repeating an identical checkpoint returns the existing row.
    Repeating a batch with different values raises an error instead
    of silently overwriting committed processing results.
    """

    if type(batch_number) is not int or batch_number < 1:
        raise ValueError(
            "batch_number must be a positive integer"
        )

    if (
        type(last_record_index) is not int
        or last_record_index < 1
    ):
        raise ValueError(
            "last_record_index must be a positive integer"
        )

    if (
        last_source_line is not None
        and (
            type(last_source_line) is not int
            or last_source_line < 1
        )
    ):
        raise ValueError(
            "last_source_line must be a positive integer "
            "or None"
        )

    _validate_processing_counts(
        processed_records=processed_records,
        accepted_records=accepted_records,
        rejected_records=rejected_records,
        error_count=error_count,
    )

    ingestion_job = _get_job(
        database_session,
        job_id,
    )
    normalised_job_id = str(ingestion_job.job_id)

    existing_checkpoint = database_session.scalar(
        select(JobCheckpoint).where(
            JobCheckpoint.job_id == normalised_job_id,
            JobCheckpoint.batch_number == batch_number,
        )
    )

    checkpoint_values = {
        "last_record_index": last_record_index,
        "last_source_line": last_source_line,
        "processed_records": processed_records,
        "accepted_records": accepted_records,
        "rejected_records": rejected_records,
        "error_count": error_count,
    }

    if existing_checkpoint is not None:
        values_match = all(
            getattr(existing_checkpoint, field_name)
            == expected_value
            for field_name, expected_value
            in checkpoint_values.items()
        )

        if not values_match:
            raise ValueError(
                "Checkpoint already exists with different values"
            )

        return existing_checkpoint

    latest_checkpoint = get_latest_checkpoint(
        database_session=database_session,
        job_id=normalised_job_id,
    )

    expected_batch_number = (
        1
        if latest_checkpoint is None
        else latest_checkpoint.batch_number + 1
    )

    if batch_number != expected_batch_number:
        raise ValueError(
            (
                f"Expected checkpoint batch "
                f"{expected_batch_number}, "
                f"received {batch_number}"
            )
        )

    if latest_checkpoint is not None:
        previous_counts = {
            "processed_records": (
                latest_checkpoint.processed_records
            ),
            "accepted_records": (
                latest_checkpoint.accepted_records
            ),
            "rejected_records": (
                latest_checkpoint.rejected_records
            ),
            "error_count": latest_checkpoint.error_count,
        }

        for field_name, previous_value in (
            previous_counts.items()
        ):
            if checkpoint_values[field_name] < previous_value:
                raise ValueError(
                    f"{field_name} cannot decrease"
                )

    checkpoint = JobCheckpoint(
        job_id=normalised_job_id,
        batch_number=batch_number,
        **checkpoint_values,
    )

    ingestion_job.processed_records = processed_records
    ingestion_job.accepted_records = accepted_records
    ingestion_job.rejected_records = rejected_records
    ingestion_job.error_count = error_count
    ingestion_job.current_batch = batch_number

    try:
        database_session.add(checkpoint)
        database_session.add(ingestion_job)
        database_session.commit()
        database_session.refresh(checkpoint)
        database_session.refresh(ingestion_job)
        return checkpoint
    except Exception:
        database_session.rollback()
        raise


def prepare_job_retry(
    database_session: Session,
    job_id: str,
) -> IngestionJob:
    """
    Prepare a failed job for retry without deleting its checkpoint.

    The worker can resume after the latest committed batch.
    """

    ingestion_job = _get_job(
        database_session,
        job_id,
    )

    if ingestion_job.status != "failed":
        raise ValueError(
            "Only a failed ingestion job can be retried"
        )

    ingestion_job.status = "queued"
    ingestion_job.retry_count += 1
    ingestion_job.completed_at = None
    ingestion_job.error_message = None

    return _commit_and_refresh(
        database_session,
        ingestion_job,
    )


def set_job_result_locations(
    database_session: Session,
    job_id: str,
    accepted_output_location: str | None = None,
    rejected_output_location: str | None = None,
) -> IngestionJob:
    """Store safe accepted and rejected output references."""

    if (
        accepted_output_location is None
        and rejected_output_location is None
    ):
        raise ValueError(
            "At least one output location is required"
        )

    ingestion_job = _get_job(
        database_session,
        job_id,
    )

    if accepted_output_location is not None:
        cleaned_accepted_location = str(
            accepted_output_location
        ).strip()

        if not cleaned_accepted_location:
            raise ValueError(
                "accepted_output_location cannot be empty"
            )

        ingestion_job.accepted_output_location = (
            cleaned_accepted_location
        )

    if rejected_output_location is not None:
        cleaned_rejected_location = str(
            rejected_output_location
        ).strip()

        if not cleaned_rejected_location:
            raise ValueError(
                "rejected_output_location cannot be empty"
            )

        ingestion_job.rejected_output_location = (
            cleaned_rejected_location
        )

    return _commit_and_refresh(
        database_session,
        ingestion_job,
    )
