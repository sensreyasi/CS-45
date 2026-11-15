from __future__ import annotations

from sqlalchemy.orm import Session

from app.auth.authorization_contract import Principal
from app.models.database_models import (
    IngestionJob,
    IngestionSubmission,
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


def get_authorized_drive_submission_file(
    *,
    database_session: Session,
    submission_file_id: str,
    principal: Principal,
) -> IngestionSubmissionFile:
    """
    Authorize a persisted Drive intake item before any external
    retrieval, storage, or queue work begins.
    """

    if principal.role != "ADMIN":
        raise IngestionSubmissionFileError(
            "Insufficient permissions."
        )

    item = get_submission_file(
        database_session,
        submission_file_id,
    )

    parent = database_session.get(
        IngestionSubmission,
        str(item.submission_id),
    )

    # Use the same not-found response for a missing parent or a
    # submission owned by another subject.
    if (
        parent is None
        or str(parent.submitted_by) != str(principal.sub)
    ):
        raise IngestionSubmissionFileError(
            "Ingestion submission file was not found."
        )

    if item.source != "google_drive":
        raise IngestionSubmissionFileError(
            "Ingestion submission file is not a Google Drive item."
        )

    if not str(item.drive_file_id or "").strip():
        raise IngestionSubmissionFileError(
            "Google Drive file identifier is missing."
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

    # A later retrieval/storage retry must never overwrite or erase
    # a file result that has already been successfully linked.
    if (
        item.file_asset_id is not None
        or item.ingestion_job_id is not None
    ):
        return item

    item.intake_status = intake_status
    item.error_code = error_code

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
