from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.database_models import (
    AcceptedRecord,
    IngestionJob,
    JobCheckpoint,
    RejectedRecord,
    ValidationError,
)
from app.services.rejection_service import (
    _create_error_key,
    _normalise_validation_error,
    _persist_rejection_without_commit,
)


@dataclass
class BatchCommitResult:
    """Result returned after committing or replaying one batch."""

    checkpoint: JobCheckpoint
    accepted_records: list[AcceptedRecord]
    rejected_records: list[RejectedRecord]
    replayed: bool


def _normalise_job_id(job_id: str) -> str:
    """Validate and normalise an ingestion-job UUID."""

    try:
        return str(UUID(str(job_id)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError(
            "job_id must be a valid UUID"
        ) from exc


def _require_job(
    database_session: Session,
    job_id: str,
) -> IngestionJob:
    """Retrieve an existing ingestion job."""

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


def _validate_positive_integer(
    name: str,
    value: int,
) -> None:
    """Validate a required positive integer."""

    if type(value) is not int or value < 1:
        raise ValueError(
            f"{name} must be a positive integer"
        )


def _validate_optional_positive_integer(
    name: str,
    value: int | None,
) -> None:
    """Validate an optional positive integer."""

    if value is not None:
        _validate_positive_integer(name, value)


def _prepare_accepted_records(
    records: list[dict[str, Any]],
    batch_number: int,
) -> list[dict[str, Any]]:
    """Validate and normalise accepted batch records."""

    if not isinstance(records, list):
        raise ValueError(
            "accepted_records must be a list"
        )

    prepared_records = []

    for record in records:
        if not isinstance(record, dict):
            raise ValueError(
                "Each accepted record must be a dictionary"
            )

        row_number = record.get(
            "row_number",
            record.get("record_index"),
        )
        record_data = record.get(
            "record_data",
            record.get("record"),
        )
        source_line = record.get("source_line")
        supplied_batch = record.get("batch_number")

        _validate_positive_integer(
            "accepted row_number",
            row_number,
        )
        _validate_optional_positive_integer(
            "accepted source_line",
            source_line,
        )

        if not isinstance(record_data, dict):
            raise ValueError(
                "Each accepted record requires record_data"
            )

        if (
            supplied_batch is not None
            and supplied_batch != batch_number
        ):
            raise ValueError(
                "Accepted record batch_number does not "
                "match the committed batch"
            )

        prepared_records.append(
            {
                "row_number": row_number,
                "source_line": source_line,
                "record_data": record_data,
            }
        )

    return prepared_records


def _prepare_rejected_records(
    records: list[dict[str, Any]],
    batch_number: int,
) -> list[dict[str, Any]]:
    """Validate and normalise rejected batch records."""

    if not isinstance(records, list):
        raise ValueError(
            "rejected_records must be a list"
        )

    prepared_records = []

    for record in records:
        if not isinstance(record, dict):
            raise ValueError(
                "Each rejected record must be a dictionary"
            )

        row_number = record.get(
            "row_number",
            record.get("record_index"),
        )
        record_data = record.get(
            "record_data",
            record.get("record"),
        )
        source_line = record.get("source_line")
        errors = record.get("errors")
        supplied_batch = record.get("batch_number")

        _validate_positive_integer(
            "rejected row_number",
            row_number,
        )
        _validate_optional_positive_integer(
            "rejected source_line",
            source_line,
        )

        if not isinstance(record_data, dict):
            raise ValueError(
                "Each rejected record requires record_data"
            )

        if not isinstance(errors, list) or not errors:
            raise ValueError(
                "Each rejected record requires at least "
                "one validation error"
            )

        if (
            supplied_batch is not None
            and supplied_batch != batch_number
        ):
            raise ValueError(
                "Rejected record batch_number does not "
                "match the committed batch"
            )

        normalised_errors = [
            _normalise_validation_error(error)
            for error in errors
        ]

        error_keys = {
            _create_error_key(
                record_index=row_number,
                source_line=source_line,
                validation_error=normalised_error,
            )
            for normalised_error in normalised_errors
        }

        prepared_records.append(
            {
                "row_number": row_number,
                "source_line": source_line,
                "record_data": record_data,
                "errors": errors,
                "error_keys": error_keys,
            }
        )

    return prepared_records


def _validate_batch_identity(
    accepted_records: list[dict[str, Any]],
    rejected_records: list[dict[str, Any]],
    last_record_index: int,
    last_source_line: int | None,
) -> None:
    """Validate stable record identities within one batch."""

    all_records = accepted_records + rejected_records

    if not all_records:
        raise ValueError(
            "A committed batch must contain at least one record"
        )

    row_numbers = [
        record["row_number"]
        for record in all_records
    ]

    if len(row_numbers) != len(set(row_numbers)):
        raise ValueError(
            "A row_number cannot appear more than once "
            "in the same batch"
        )

    if max(row_numbers) != last_record_index:
        raise ValueError(
            "last_record_index must equal the highest "
            "row_number in the batch"
        )

    source_lines = [
        record["source_line"]
        for record in all_records
        if record["source_line"] is not None
    ]

    if source_lines:
        if last_source_line is None:
            raise ValueError(
                "last_source_line is required when batch "
                "records contain source_line values"
            )

        if max(source_lines) > last_source_line:
            raise ValueError(
                "last_source_line cannot be before a "
                "record source_line"
            )


def _get_checkpoint(
    database_session: Session,
    job_id: str,
    batch_number: int,
) -> JobCheckpoint | None:
    """Retrieve one checkpoint by job and batch."""

    return database_session.scalar(
        select(JobCheckpoint).where(
            JobCheckpoint.job_id == job_id,
            JobCheckpoint.batch_number == batch_number,
        )
    )


def _get_latest_checkpoint(
    database_session: Session,
    job_id: str,
) -> JobCheckpoint | None:
    """Retrieve the newest committed checkpoint."""

    return database_session.scalar(
        select(JobCheckpoint)
        .where(JobCheckpoint.job_id == job_id)
        .order_by(JobCheckpoint.batch_number.desc())
        .limit(1)
    )


def _get_batch_rows(
    database_session: Session,
    job_id: str,
    batch_number: int,
) -> tuple[list[AcceptedRecord], list[RejectedRecord]]:
    """Retrieve accepted and rejected rows for one batch."""

    accepted_rows = list(
        database_session.scalars(
            select(AcceptedRecord)
            .where(
                AcceptedRecord.job_id == job_id,
                AcceptedRecord.batch_number
                == batch_number,
            )
            .order_by(AcceptedRecord.row_number)
        ).all()
    )

    rejected_rows = list(
        database_session.scalars(
            select(RejectedRecord)
            .where(
                RejectedRecord.job_id == job_id,
                RejectedRecord.batch_number
                == batch_number,
            )
            .order_by(RejectedRecord.row_number)
        ).all()
    )

    return accepted_rows, rejected_rows


def _get_batch_error_keys(
    database_session: Session,
    job_id: str,
    batch_number: int,
) -> set[str]:
    """Retrieve all structured error keys for one batch."""

    return set(
        database_session.scalars(
            select(ValidationError.error_key)
            .join(
                RejectedRecord,
                ValidationError.rejected_record_id
                == RejectedRecord.id,
            )
            .where(
                RejectedRecord.job_id == job_id,
                RejectedRecord.batch_number
                == batch_number,
            )
        ).all()
    )


def _expected_error_keys(
    rejected_records: list[dict[str, Any]],
) -> set[str]:
    """Return the unique expected error keys for a batch."""

    error_keys: set[str] = set()

    for record in rejected_records:
        error_keys.update(record["error_keys"])

    return error_keys


def _validate_stored_rows(
    accepted_rows: list[AcceptedRecord],
    rejected_rows: list[RejectedRecord],
    accepted_records: list[dict[str, Any]],
    rejected_records: list[dict[str, Any]],
) -> None:
    """Ensure replayed or staged rows match their inputs."""

    accepted_by_row = {
        row.row_number: row
        for row in accepted_rows
    }
    rejected_by_row = {
        row.row_number: row
        for row in rejected_rows
    }

    if set(accepted_by_row) != {
        record["row_number"]
        for record in accepted_records
    }:
        raise ValueError(
            "Stored accepted rows do not match "
            "the batch replay"
        )

    if set(rejected_by_row) != {
        record["row_number"]
        for record in rejected_records
    }:
        raise ValueError(
            "Stored rejected rows do not match "
            "the batch replay"
        )

    for record in accepted_records:
        stored_record = accepted_by_row[
            record["row_number"]
        ]

        if (
            stored_record.record_data
            != record["record_data"]
            or stored_record.source_line
            != record["source_line"]
        ):
            raise ValueError(
                "Stored accepted record conflicts "
                "with the batch replay"
            )

    for record in rejected_records:
        stored_record = rejected_by_row[
            record["row_number"]
        ]

        if (
            stored_record.record_data
            != record["record_data"]
            or stored_record.source_line
            != record["source_line"]
        ):
            raise ValueError(
                "Stored rejected record conflicts "
                "with the batch replay"
            )


def _stage_accepted_record(
    database_session: Session,
    job_id: str,
    batch_number: int,
    record: dict[str, Any],
) -> AcceptedRecord:
    """Insert or safely reuse one accepted record."""

    accepted_record = database_session.scalar(
        select(AcceptedRecord).where(
            AcceptedRecord.job_id == job_id,
            AcceptedRecord.row_number
            == record["row_number"],
        )
    )

    if accepted_record is None:
        accepted_record = AcceptedRecord(
            job_id=job_id,
            row_number=record["row_number"],
            source_line=record["source_line"],
            batch_number=batch_number,
            record_data=record["record_data"],
        )
        database_session.add(accepted_record)
        database_session.flush()

        return accepted_record

    if (
        accepted_record.record_data
        != record["record_data"]
    ):
        raise ValueError(
            "Accepted record already exists with "
            "different record_data"
        )

    if (
        accepted_record.source_line is not None
        and record["source_line"] is not None
        and accepted_record.source_line
        != record["source_line"]
    ):
        raise ValueError(
            "Accepted record already exists with "
            "a different source_line"
        )

    if (
        accepted_record.batch_number is not None
        and accepted_record.batch_number
        != batch_number
    ):
        raise ValueError(
            "Accepted record already belongs to "
            "a different batch"
        )

    if (
        accepted_record.source_line is None
        and record["source_line"] is not None
    ):
        accepted_record.source_line = (
            record["source_line"]
        )

    if accepted_record.batch_number is None:
        accepted_record.batch_number = batch_number

    return accepted_record


def _validate_checkpoint_replay(
    database_session: Session,
    checkpoint: JobCheckpoint,
    accepted_records: list[dict[str, Any]],
    rejected_records: list[dict[str, Any]],
    last_record_index: int,
    last_source_line: int | None,
) -> BatchCommitResult:
    """Validate and return an already committed batch."""

    if (
        checkpoint.last_record_index
        != last_record_index
        or checkpoint.last_source_line
        != last_source_line
    ):
        raise ValueError(
            "Checkpoint replay has different "
            "record boundaries"
        )

    previous_checkpoint = None

    if checkpoint.batch_number > 1:
        previous_checkpoint = _get_checkpoint(
            database_session=database_session,
            job_id=str(checkpoint.job_id),
            batch_number=checkpoint.batch_number - 1,
        )

        if previous_checkpoint is None:
            raise ValueError(
                "Previous checkpoint is missing"
            )

    previous_processed = (
        previous_checkpoint.processed_records
        if previous_checkpoint is not None
        else 0
    )
    previous_accepted = (
        previous_checkpoint.accepted_records
        if previous_checkpoint is not None
        else 0
    )
    previous_rejected = (
        previous_checkpoint.rejected_records
        if previous_checkpoint is not None
        else 0
    )
    previous_errors = (
        previous_checkpoint.error_count
        if previous_checkpoint is not None
        else 0
    )

    expected_error_keys = _expected_error_keys(
        rejected_records
    )

    expected_counts = {
        "processed_records": (
            previous_processed
            + len(accepted_records)
            + len(rejected_records)
        ),
        "accepted_records": (
            previous_accepted + len(accepted_records)
        ),
        "rejected_records": (
            previous_rejected + len(rejected_records)
        ),
        "error_count": (
            previous_errors + len(expected_error_keys)
        ),
    }

    for field_name, expected_value in (
        expected_counts.items()
    ):
        if (
            getattr(checkpoint, field_name)
            != expected_value
        ):
            raise ValueError(
                "Checkpoint counts conflict with "
                "the batch replay"
            )

    accepted_rows, rejected_rows = _get_batch_rows(
        database_session=database_session,
        job_id=str(checkpoint.job_id),
        batch_number=checkpoint.batch_number,
    )

    _validate_stored_rows(
        accepted_rows=accepted_rows,
        rejected_rows=rejected_rows,
        accepted_records=accepted_records,
        rejected_records=rejected_records,
    )

    stored_error_keys = _get_batch_error_keys(
        database_session=database_session,
        job_id=str(checkpoint.job_id),
        batch_number=checkpoint.batch_number,
    )

    if stored_error_keys != expected_error_keys:
        raise ValueError(
            "Stored validation errors conflict "
            "with the batch replay"
        )

    return BatchCommitResult(
        checkpoint=checkpoint,
        accepted_records=accepted_rows,
        rejected_records=rejected_rows,
        replayed=True,
    )


def commit_ingestion_batch(
    database_session: Session,
    job_id: str,
    batch_number: int,
    last_record_index: int,
    last_source_line: int | None,
    accepted_records: list[dict[str, Any]],
    rejected_records: list[dict[str, Any]],
) -> BatchCommitResult:
    """
    Atomically persist one completed ingestion batch.

    Accepted rows, rejected rows, validation errors, cumulative
    job counts and the checkpoint are committed together. Repeating
    an identical completed batch returns the existing checkpoint
    without creating duplicate rows.
    """

    _validate_positive_integer(
        "batch_number",
        batch_number,
    )
    _validate_positive_integer(
        "last_record_index",
        last_record_index,
    )
    _validate_optional_positive_integer(
        "last_source_line",
        last_source_line,
    )

    ingestion_job = _require_job(
        database_session,
        job_id,
    )
    normalised_job_id = str(ingestion_job.job_id)

    prepared_accepted = _prepare_accepted_records(
        records=accepted_records,
        batch_number=batch_number,
    )
    prepared_rejected = _prepare_rejected_records(
        records=rejected_records,
        batch_number=batch_number,
    )

    _validate_batch_identity(
        accepted_records=prepared_accepted,
        rejected_records=prepared_rejected,
        last_record_index=last_record_index,
        last_source_line=last_source_line,
    )

    existing_checkpoint = _get_checkpoint(
        database_session=database_session,
        job_id=normalised_job_id,
        batch_number=batch_number,
    )

    if existing_checkpoint is not None:
        return _validate_checkpoint_replay(
            database_session=database_session,
            checkpoint=existing_checkpoint,
            accepted_records=prepared_accepted,
            rejected_records=prepared_rejected,
            last_record_index=last_record_index,
            last_source_line=last_source_line,
        )

    latest_checkpoint = _get_latest_checkpoint(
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
            f"Expected batch {expected_batch_number}, "
            f"received {batch_number}"
        )

    previous_last_record_index = (
        latest_checkpoint.last_record_index
        if latest_checkpoint is not None
        else 0
    )

    if any(
        record["row_number"]
        <= previous_last_record_index
        for record
        in prepared_accepted + prepared_rejected
    ):
        raise ValueError(
            "Batch row numbers must follow the "
            "previous checkpoint"
        )

    previous_processed = (
        latest_checkpoint.processed_records
        if latest_checkpoint is not None
        else 0
    )
    previous_accepted = (
        latest_checkpoint.accepted_records
        if latest_checkpoint is not None
        else 0
    )
    previous_rejected = (
        latest_checkpoint.rejected_records
        if latest_checkpoint is not None
        else 0
    )
    previous_errors = (
        latest_checkpoint.error_count
        if latest_checkpoint is not None
        else 0
    )

    try:
        for record in prepared_accepted:
            _stage_accepted_record(
                database_session=database_session,
                job_id=normalised_job_id,
                batch_number=batch_number,
                record=record,
            )

        for record in prepared_rejected:
            _persist_rejection_without_commit(
                database_session=database_session,
                normalised_job_id=normalised_job_id,
                row_number=record["row_number"],
                record_data=record["record_data"],
                validation_errors=record["errors"],
                source_line=record["source_line"],
                batch_number=batch_number,
            )

        database_session.flush()

        stored_accepted, stored_rejected = (
            _get_batch_rows(
                database_session=database_session,
                job_id=normalised_job_id,
                batch_number=batch_number,
            )
        )

        _validate_stored_rows(
            accepted_rows=stored_accepted,
            rejected_rows=stored_rejected,
            accepted_records=prepared_accepted,
            rejected_records=prepared_rejected,
        )

        expected_error_keys = _expected_error_keys(
            prepared_rejected
        )
        stored_error_keys = _get_batch_error_keys(
            database_session=database_session,
            job_id=normalised_job_id,
            batch_number=batch_number,
        )

        if stored_error_keys != expected_error_keys:
            raise ValueError(
                "Stored validation errors do not match "
                "the committed batch"
            )

        processed_count = (
            previous_processed
            + len(stored_accepted)
            + len(stored_rejected)
        )
        accepted_count = (
            previous_accepted + len(stored_accepted)
        )
        rejected_count = (
            previous_rejected + len(stored_rejected)
        )
        error_count = (
            previous_errors + len(stored_error_keys)
        )

        checkpoint = JobCheckpoint(
            job_id=normalised_job_id,
            batch_number=batch_number,
            last_record_index=last_record_index,
            last_source_line=last_source_line,
            processed_records=processed_count,
            accepted_records=accepted_count,
            rejected_records=rejected_count,
            error_count=error_count,
        )

        ingestion_job.processed_records = (
            processed_count
        )
        ingestion_job.accepted_records = accepted_count
        ingestion_job.rejected_records = rejected_count
        ingestion_job.error_count = error_count
        ingestion_job.current_batch = batch_number

        database_session.add(checkpoint)
        database_session.add(ingestion_job)
        database_session.commit()

        database_session.refresh(checkpoint)

        for accepted_record in stored_accepted:
            database_session.refresh(accepted_record)

        for rejected_record in stored_rejected:
            database_session.refresh(rejected_record)

        return BatchCommitResult(
            checkpoint=checkpoint,
            accepted_records=stored_accepted,
            rejected_records=stored_rejected,
            replayed=False,
        )

    except Exception:
        database_session.rollback()
        raise
