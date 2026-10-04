"""Database-backed dataset ownership and permission repository."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.database_models import (
    Dataset,
    DatasetPermission,
    FileAsset,
    IngestionJob,
)

READ_PERMISSION = "READ"
MAXIMUM_SUBJECT_LENGTH = 255


def _clean_subject(subject: str, field_name: str) -> str:
    """Validate and normalise one authenticated subject identifier."""

    if not isinstance(subject, str):
        raise TypeError(f"{field_name} must be a string")

    cleaned_subject = subject.strip()

    if not cleaned_subject:
        raise ValueError(f"{field_name} cannot be empty")

    if len(cleaned_subject) > MAXIMUM_SUBJECT_LENGTH:
        raise ValueError(
            f"{field_name} cannot exceed "
            f"{MAXIMUM_SUBJECT_LENGTH} characters"
        )

    return cleaned_subject


def _normalise_dataset_id(dataset_id: int) -> int:
    """Validate a database dataset identifier."""

    if type(dataset_id) is not int or dataset_id < 1:
        raise ValueError(
            "dataset_id must be a positive integer"
        )

    return dataset_id


def _normalise_job_id(job_id: str) -> str:
    """Validate and normalise an ingestion-job UUID."""

    try:
        return str(UUID(str(job_id)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError(
            "job_id must be a valid UUID"
        ) from exc


def get_dataset_owner_sub(
    database_session: Session,
    dataset_id: int,
) -> str | None:
    """Return the owner subject for an existing dataset."""

    normalised_dataset_id = _normalise_dataset_id(dataset_id)

    dataset = database_session.get(
        Dataset,
        normalised_dataset_id,
    )

    if dataset is None:
        return None

    return str(dataset.owner)


def has_dataset_read_grant(
    database_session: Session,
    dataset_id: int,
    subject: str,
) -> bool:
    """Return whether a subject has an explicit READ grant."""

    normalised_dataset_id = _normalise_dataset_id(dataset_id)
    cleaned_subject = _clean_subject(subject, "subject")

    permission_id = database_session.scalar(
        select(DatasetPermission.id).where(
            DatasetPermission.dataset_id
            == normalised_dataset_id,
            DatasetPermission.subject == cleaned_subject,
            DatasetPermission.permission == READ_PERMISSION,
        )
    )

    return permission_id is not None


def grant_dataset_read_permission(
    database_session: Session,
    dataset_id: int,
    subject: str,
    granted_by: str,
) -> DatasetPermission:
    """Grant idempotent READ access to one dataset."""

    normalised_dataset_id = _normalise_dataset_id(dataset_id)
    cleaned_subject = _clean_subject(subject, "subject")
    cleaned_granted_by = _clean_subject(
        granted_by,
        "granted_by",
    )

    dataset = database_session.get(
        Dataset,
        normalised_dataset_id,
    )

    if dataset is None:
        raise ValueError(
            f"Dataset {normalised_dataset_id} does not exist"
        )

    existing_permission = database_session.scalar(
        select(DatasetPermission).where(
            DatasetPermission.dataset_id
            == normalised_dataset_id,
            DatasetPermission.subject == cleaned_subject,
            DatasetPermission.permission == READ_PERMISSION,
        )
    )

    if existing_permission is not None:
        return existing_permission

    permission = DatasetPermission(
        dataset_id=normalised_dataset_id,
        subject=cleaned_subject,
        permission=READ_PERMISSION,
        granted_by=cleaned_granted_by,
    )

    try:
        database_session.add(permission)
        database_session.commit()
        database_session.refresh(permission)
        return permission
    except Exception:
        database_session.rollback()
        raise


def revoke_dataset_read_permission(
    database_session: Session,
    dataset_id: int,
    subject: str,
) -> bool:
    """Revoke READ access and report whether a grant existed."""

    normalised_dataset_id = _normalise_dataset_id(dataset_id)
    cleaned_subject = _clean_subject(subject, "subject")

    permission = database_session.scalar(
        select(DatasetPermission).where(
            DatasetPermission.dataset_id
            == normalised_dataset_id,
            DatasetPermission.subject == cleaned_subject,
            DatasetPermission.permission == READ_PERMISSION,
        )
    )

    if permission is None:
        return False

    try:
        database_session.delete(permission)
        database_session.commit()
        return True
    except Exception:
        database_session.rollback()
        raise


def get_job_dataset_id(
    database_session: Session,
    job_id: str,
) -> int | None:
    """Resolve an ingestion job to its logical dataset."""

    normalised_job_id = _normalise_job_id(job_id)

    dataset_id = database_session.scalar(
        select(FileAsset.dataset_id)
        .join(
            IngestionJob,
            IngestionJob.file_id == FileAsset.id,
        )
        .where(
            IngestionJob.job_id == normalised_job_id
        )
    )

    if dataset_id is None:
        return None

    return int(dataset_id)


class SqlAlchemyDatasetScopeReader:
    """Adapter implementing the W8-01 DatasetScopeReader protocol."""

    def __init__(self, database_session: Session) -> None:
        self.database_session = database_session

    def get_dataset_owner_sub(
        self,
        dataset_id: int,
    ) -> str | None:
        return get_dataset_owner_sub(
            self.database_session,
            dataset_id,
        )

    def has_dataset_read_grant(
        self,
        dataset_id: int,
        subject: str,
    ) -> bool:
        return has_dataset_read_grant(
            self.database_session,
            dataset_id,
            subject,
        )

    def get_job_dataset_id(
        self,
        job_id: str,
    ) -> int | None:
        return get_job_dataset_id(
            self.database_session,
            job_id,
        )
