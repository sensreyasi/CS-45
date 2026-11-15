import json
from hashlib import sha256
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.database_models import (
    IngestionJob,
    RejectedRecord,
    ValidationError,
)

MAX_PAGE_SIZE = 200
MAX_VALUE_PREVIEW_LENGTH = 200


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
) -> str:
    """Return a normalised ID for an existing ingestion job."""

    normalised_job_id = _normalise_job_id(job_id)

    ingestion_job = database_session.get(
        IngestionJob,
        normalised_job_id,
    )

    if ingestion_job is None:
        raise ValueError(
            f"Ingestion job {normalised_job_id} does not exist"
        )

    return normalised_job_id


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


def _clean_optional_text(
    value: Any,
    maximum_length: int,
    field_name: str,
) -> str | None:
    """Normalise optional text and enforce its database limit."""

    if value is None:
        return None

    cleaned_value = str(value).strip()

    if not cleaned_value:
        return None

    if len(cleaned_value) > maximum_length:
        raise ValueError(
            f"{field_name} cannot exceed "
            f"{maximum_length} characters"
        )

    return cleaned_value


def _create_safe_value_preview(value: Any) -> str | None:
    """
    Create a bounded preview from a caller-supplied preview value.

    Callers should pass only the minimum value required to explain
    the validation failure. The full rejected record remains in
    rejected_records.record_data.
    """

    if value is None:
        return None

    if isinstance(value, str):
        preview = value
    else:
        try:
            preview = json.dumps(
                value,
                sort_keys=True,
                ensure_ascii=False,
                default=str,
            )
        except (TypeError, ValueError):
            preview = str(value)

    preview = preview.strip()

    if not preview:
        return None

    if len(preview) > MAX_VALUE_PREVIEW_LENGTH:
        return (
            preview[: MAX_VALUE_PREVIEW_LENGTH - 3]
            + "..."
        )

    return preview


def _normalise_validation_error(
    validation_error: dict[str, Any],
) -> dict[str, str | None]:
    """Validate one structured rejection reason."""

    if not isinstance(validation_error, dict):
        raise TypeError(
            "Each validation error must be a dictionary"
        )

    reason_code = validation_error.get(
        "reason_code",
        validation_error.get("code"),
    )
    message = validation_error.get("message")

    cleaned_reason_code = str(reason_code or "").strip()
    cleaned_message = str(message or "").strip()

    if not cleaned_reason_code:
        raise ValueError(
            "Each validation error requires a reason_code"
        )

    if len(cleaned_reason_code) > 100:
        raise ValueError(
            "reason_code cannot exceed 100 characters"
        )

    if not cleaned_message:
        raise ValueError(
            "Each validation error requires a message"
        )

    field_path = _clean_optional_text(
        value=validation_error.get("field_path"),
        maximum_length=500,
        field_name="field_path",
    )

    value_preview = _create_safe_value_preview(
        validation_error.get("value_preview")
    )

    return {
        "field_path": field_path,
        "reason_code": cleaned_reason_code,
        "message": cleaned_message,
        "value_preview": value_preview,
    }


def _create_error_key(
    record_index: int,
    source_line: int | None,
    validation_error: dict[str, str | None],
) -> str:
    """
    Create a deterministic key for retry duplicate prevention.

    The database uniqueness rule combines this key with job_id.
    """

    key_payload = {
        "record_index": record_index,
        "source_line": source_line,
        "field_path": validation_error["field_path"],
        "reason_code": validation_error["reason_code"],
        "message": validation_error["message"],
        "value_preview": validation_error["value_preview"],
    }

    encoded_payload = json.dumps(
        key_payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")

    return sha256(encoded_payload).hexdigest()


def _create_legacy_error_reason(
    validation_errors: list[dict[str, str | None]],
) -> str:
    """
    Create the Week 5 error_reason string for API compatibility.
    """

    messages: list[str] = []

    for validation_error in validation_errors:
        message = str(validation_error["message"])

        if message not in messages:
            messages.append(message)

    return "; ".join(messages)


def _persist_rejection_without_commit(
    database_session: Session,
    normalised_job_id: str,
    row_number: int,
    record_data: dict[str, Any],
    validation_errors: list[dict[str, Any]],
    source_line: int | None,
    batch_number: int | None,
) -> RejectedRecord:
    """Persist one rejection inside the caller's transaction."""

    _validate_positive_integer(
        "row_number",
        row_number,
    )
    _validate_optional_positive_integer(
        "source_line",
        source_line,
    )
    _validate_optional_positive_integer(
        "batch_number",
        batch_number,
    )

    if not isinstance(record_data, dict):
        raise TypeError(
            "record_data must be a dictionary"
        )

    if (
        not isinstance(validation_errors, list)
        or not validation_errors
    ):
        raise ValueError(
            "At least one validation error is required"
        )

    normalised_errors = [
        _normalise_validation_error(validation_error)
        for validation_error in validation_errors
    ]

    legacy_error_reason = _create_legacy_error_reason(
        normalised_errors
    )

    rejected_record = database_session.scalar(
        select(RejectedRecord).where(
            RejectedRecord.job_id == normalised_job_id,
            RejectedRecord.row_number == row_number,
        )
    )

    if rejected_record is None:
        rejected_record = RejectedRecord(
            job_id=normalised_job_id,
            row_number=row_number,
            source_line=source_line,
            batch_number=batch_number,
            record_data=record_data,
            error_reason=legacy_error_reason,
        )

        database_session.add(rejected_record)
        database_session.flush()

    else:
        if rejected_record.record_data != record_data:
            raise ValueError(
                "Rejected record already exists with "
                "different record_data"
            )

        if (
            rejected_record.source_line is not None
            and source_line is not None
            and rejected_record.source_line != source_line
        ):
            raise ValueError(
                "Rejected record already exists with "
                "a different source_line"
            )

        if (
            rejected_record.batch_number is not None
            and batch_number is not None
            and rejected_record.batch_number != batch_number
        ):
            raise ValueError(
                "Rejected record already exists with "
                "a different batch_number"
            )

        if (
            rejected_record.source_line is None
            and source_line is not None
        ):
            rejected_record.source_line = source_line

        if (
            rejected_record.batch_number is None
            and batch_number is not None
        ):
            rejected_record.batch_number = batch_number

        rejected_record.error_reason = legacy_error_reason

    for normalised_error in normalised_errors:
        error_key = _create_error_key(
            record_index=row_number,
            source_line=source_line,
            validation_error=normalised_error,
        )

        existing_error = database_session.scalar(
            select(ValidationError).where(
                ValidationError.job_id
                == normalised_job_id,
                ValidationError.error_key
                == error_key,
            )
        )

        if existing_error is not None:
            if (
                existing_error.rejected_record_id
                != rejected_record.id
            ):
                raise ValueError(
                    "Validation error key is already linked "
                    "to a different rejected record"
                )

            continue

        database_session.add(
            ValidationError(
                job_id=normalised_job_id,
                rejected_record_id=rejected_record.id,
                record_index=row_number,
                source_line=source_line,
                field_path=normalised_error["field_path"],
                reason_code=normalised_error["reason_code"],
                message=normalised_error["message"],
                value_preview=normalised_error[
                    "value_preview"
                ],
                error_key=error_key,
            )
        )

    return rejected_record


def save_structured_rejection(
    database_session: Session,
    job_id: str,
    row_number: int,
    record_data: dict[str, Any],
    validation_errors: list[dict[str, Any]],
    source_line: int | None = None,
    batch_number: int | None = None,
) -> RejectedRecord:
    """
    Persist one rejected record and its structured errors.

    Repeating the same record and errors is idempotent.
    """

    normalised_job_id = _require_job(
        database_session,
        job_id,
    )

    try:
        rejected_record = _persist_rejection_without_commit(
            database_session=database_session,
            normalised_job_id=normalised_job_id,
            row_number=row_number,
            record_data=record_data,
            validation_errors=validation_errors,
            source_line=source_line,
            batch_number=batch_number,
        )

        database_session.commit()
        database_session.refresh(rejected_record)

        return rejected_record

    except Exception:
        database_session.rollback()
        raise


def save_structured_rejections(
    database_session: Session,
    job_id: str,
    records: list[dict[str, Any]],
) -> list[RejectedRecord]:
    """
    Atomically persist a batch of structured rejections.

    If any record is invalid, the entire batch is rolled back.
    """

    normalised_job_id = _require_job(
        database_session,
        job_id,
    )

    if not isinstance(records, list):
        raise TypeError(
            "records must be a list"
        )

    if not records:
        return []

    saved_records: list[RejectedRecord] = []

    try:
        for record in records:
            if not isinstance(record, dict):
                raise TypeError(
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
            validation_errors = record.get("errors")

            saved_record = _persist_rejection_without_commit(
                database_session=database_session,
                normalised_job_id=normalised_job_id,
                row_number=row_number,
                record_data=record_data,
                validation_errors=validation_errors,
                source_line=record.get("source_line"),
                batch_number=record.get("batch_number"),
            )

            saved_records.append(saved_record)

        database_session.commit()

        for saved_record in saved_records:
            database_session.refresh(saved_record)

        return saved_records

    except Exception:
        database_session.rollback()
        raise


def get_rejection_page(
    database_session: Session,
    job_id: str,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[RejectedRecord], int]:
    """
    Return a deterministic page of rejected records.

    Structured validation_errors are loaded with each record.
    """

    normalised_job_id = _require_job(
        database_session,
        job_id,
    )

    if (
        type(limit) is not int
        or limit < 1
        or limit > MAX_PAGE_SIZE
    ):
        raise ValueError(
            f"limit must be between 1 and {MAX_PAGE_SIZE}"
        )

    if type(offset) is not int or offset < 0:
        raise ValueError(
            "offset must be a non-negative integer"
        )

    total = database_session.scalar(
        select(func.count(RejectedRecord.id)).where(
            RejectedRecord.job_id == normalised_job_id
        )
    )

    rejected_records = list(
        database_session.scalars(
            select(RejectedRecord)
            .options(
                selectinload(
                    RejectedRecord.validation_errors
                )
            )
            .where(
                RejectedRecord.job_id
                == normalised_job_id
            )
            .order_by(
                RejectedRecord.row_number.asc(),
                RejectedRecord.id.asc(),
            )
            .offset(offset)
            .limit(limit)
        ).all()
    )

    return rejected_records, int(total or 0)


def get_validation_error_count(
    database_session: Session,
    job_id: str,
) -> int:
    """Return the structured validation-error count for a job."""

    normalised_job_id = _require_job(
        database_session,
        job_id,
    )

    count = database_session.scalar(
        select(func.count(ValidationError.id)).where(
            ValidationError.job_id == normalised_job_id
        )
    )

    return int(count or 0)


def stage_structured_rejection(
    database_session: Session,
    job_id: str,
    row_number: int,
    record_data: dict[str, Any],
    validation_errors: list[dict[str, Any]],
    source_line: int | None = None,
    batch_number: int | None = None,
) -> RejectedRecord:
    """Stage a structured rejection without commit or rollback.

    The surrounding batch coordinator owns the transaction.
    """
    normalised_job_id = _require_job(database_session, job_id)

    return _persist_rejection_without_commit(
        database_session=database_session,
        normalised_job_id=normalised_job_id,
        row_number=row_number,
        record_data=record_data,
        validation_errors=validation_errors,
        source_line=source_line,
        batch_number=batch_number,
    )
