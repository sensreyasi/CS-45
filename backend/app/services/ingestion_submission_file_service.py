from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.database_models import (
    IngestionJob,
    IngestionSubmissionFile,
)


class IngestionSubmissionFileError(RuntimeError):
    """Raised when a submission file result cannot be updated."""


def get_submission_file(
    database_session: Session,
    submission_file_id: str,
) -> IngestionSubmissionFile:
    item = database_session.get(
        IngestionSubmissionFile,
        str(submission_file_id),
    )

    if item is None:
        raise IngestionSubmissionFileError(
            "Ingestion submission file was not found."
        )

    return item


def mark_submission_file_failure(
    *,
    database_session: Session,
    submission_file_id: str,
    intake_status: str,
    error_code: str,
) -> IngestionSubmissionFile:
    item = get_submission_file(
        database_session,
        submission_file_id,
    )

    item.intake_status = intake_status
    item.error_code = error_code

    # Retrieval/storage failed before a usable processing link.
    item.file_asset_id = None
    item.ingestion_job_id = None

    database_session.commit()
    database_session.refresh(item)

    return item


def link_submission_file_to_job(
    *,
    database_session: Session,
    submission_file_id: str,
    job_id: str,
    intake_status: str,
) -> IngestionSubmissionFile:
    item = get_submission_file(
        database_session,
        submission_file_id,
    )

    job = database_session.get(
        IngestionJob,
        str(job_id),
    )

    if job is None:
        raise IngestionSubmissionFileError(
            "Ingestion job was not found."
        )

    item.file_asset_id = job.file_id
    item.ingestion_job_id = str(job.job_id)
    item.intake_status = intake_status
    item.error_code = None

    database_session.commit()
    database_session.refresh(item)

    return item
