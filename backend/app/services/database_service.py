from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.database_models import (
    AcceptedRecord,
    Dataset,
    FileAsset,
    IngestionJob,
    IngestionSubmissionFile,
    RejectedRecord,
    SchemaConfigurationVersion,
)
from app.services.schema_configuration_contract import (
    SchemaConfigurationInactiveError,
    SchemaConfigurationNotFoundError,
)
from app.services.target_profile_contract import (
    TargetProfileInactiveError,
    TargetProfileNotFoundError,
)
from app.services.target_profile_repository import (
    TargetProfileInactiveError as RepositoryTargetProfileInactiveError,
)
from app.services.target_profile_repository import (
    TargetProfileRepository,
    TargetProfileUnavailableError,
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

LEGACY_DATASET_OWNER_SUB = "legacy-system-owner"


def _normalise_job_id(job_id: str) -> str:
    """Validate and normalise a UUID supplied as a string."""

    try:
        return str(UUID(str(job_id)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError("job_id must be a valid UUID") from exc


def _commit_and_refresh(database_session: Session, database_object):
    """Commit one object and roll back automatically if it fails."""

    try:
        database_session.add(database_object)
        database_session.commit()
        database_session.refresh(database_object)
        return database_object
    except Exception:
        database_session.rollback()
        raise


def create_dataset(
    database_session: Session,
    name: str,
    description: str | None = None,
    owner_sub: str = LEGACY_DATASET_OWNER_SUB,
) -> Dataset:
    """Create a logical dataset owned by one authenticated subject."""

    cleaned_name = name.strip()

    if not cleaned_name:
        raise ValueError("Dataset name cannot be empty")

    if not isinstance(owner_sub, str):
        raise TypeError("owner_sub must be a string")

    cleaned_owner_sub = owner_sub.strip()

    if not cleaned_owner_sub:
        raise ValueError("owner_sub cannot be empty")

    if len(cleaned_owner_sub) > 255:
        raise ValueError(
            "owner_sub cannot exceed 255 characters"
        )

    dataset = Dataset(
        name=cleaned_name,
        description=description,
        owner=cleaned_owner_sub,
    )

    return _commit_and_refresh(database_session, dataset)


def create_file_asset(
    database_session: Session,
    dataset_id: int,
    original_filename: str,
    stored_filename: str,
    file_size: int,
    checksum_sha256: str,
) -> FileAsset:
    """Store metadata describing an uploaded file."""

    dataset = database_session.get(Dataset, dataset_id)

    if dataset is None:
        raise ValueError(f"Dataset {dataset_id} does not exist")

    if file_size < 0:
        raise ValueError("file_size cannot be negative")

    cleaned_checksum = checksum_sha256.strip().lower()

    if len(cleaned_checksum) != 64:
        raise ValueError(
            "checksum_sha256 must contain exactly 64 characters"
        )

    if not original_filename.strip():
        raise ValueError("original_filename cannot be empty")

    if not stored_filename.strip():
        raise ValueError("stored_filename cannot be empty")

    file_asset = FileAsset(
        dataset_id=dataset_id,
        original_filename=original_filename.strip(),
        stored_filename=stored_filename.strip(),
        file_size=file_size,
        checksum_sha256=cleaned_checksum,
    )

    return _commit_and_refresh(database_session, file_asset)


def create_ingestion_job(
    database_session: Session,
    job_id: str,
    file_id: int,
    status: str = "received",
    validation_config: dict[str, Any] | None = None,
    schema_configuration_version_id: UUID | str | None = None,
    target_profile_version_id: UUID | str | None = None,
    submission_file: IngestionSubmissionFile | None = None,
) -> IngestionJob:
    """Create an ingestion job and persist its submission link when provided."""

    normalised_job_id = _normalise_job_id(job_id)
    cleaned_status = status.strip().lower()

    if cleaned_status not in VALID_JOB_STATUSES:
        raise ValueError(f"Unsupported ingestion status: {status}")

    file_asset = database_session.get(FileAsset, file_id)
    if file_asset is None:
        raise ValueError(f"File asset {file_id} does not exist")

    normalised_schema_version_id = None
    if schema_configuration_version_id is not None:
        try:
            normalised_schema_version_id = str(
                UUID(str(schema_configuration_version_id))
            )
        except (TypeError, ValueError, AttributeError) as exc:
            raise ValueError(
                "schema_configuration_version_id must be a valid UUID"
            ) from exc

        schema_version = database_session.get(
            SchemaConfigurationVersion,
            normalised_schema_version_id,
        )
        if schema_version is None:
            raise SchemaConfigurationNotFoundError(
                "Schema configuration version not found"
            )

        if not schema_version.is_active or not schema_version.configuration.is_active:
            raise SchemaConfigurationInactiveError(
                "Schema configuration version is inactive"
            )

    normalised_target_version_id = None
    if target_profile_version_id is not None:
        if normalised_schema_version_id is None:
            raise ValueError(
                "Typed ingestion requires a schema configuration version"
            )

        try:
            target_version = TargetProfileRepository(
                database_session
            ).resolve_active_version(target_profile_version_id)
        except TargetProfileUnavailableError as exc:
            raise TargetProfileNotFoundError("Target profile not found") from exc
        except RepositoryTargetProfileInactiveError as exc:
            raise TargetProfileInactiveError("Target profile is inactive") from exc

        normalised_target_version_id = target_version.id

    ingestion_job = IngestionJob(
        job_id=normalised_job_id,
        file_id=file_id,
        schema_configuration_version_id=normalised_schema_version_id,
        target_profile_version_id=normalised_target_version_id,
        status=cleaned_status,
        validation_config=dict(validation_config or {}),
    )

    if cleaned_status in {"running", "processing"}:
        ingestion_job.started_at = datetime.now(timezone.utc)

    if submission_file is None:
        return _commit_and_refresh(database_session, ingestion_job)

    try:
        database_session.add(ingestion_job)
        database_session.flush()

        submission_file.file_asset_id = file_id
        submission_file.ingestion_job_id = normalised_job_id
        submission_file.intake_status = "linked"
        submission_file.error_code = None

        database_session.commit()
    except Exception:
        database_session.rollback()
        raise

    return ingestion_job


def get_ingestion_job(
    database_session: Session,
    job_id: str,
) -> IngestionJob | None:
    """Retrieve an ingestion job using Sreya's UUID string."""

    normalised_job_id = _normalise_job_id(job_id)

    return database_session.get(
        IngestionJob,
        normalised_job_id,
    )


def start_job(
    database_session: Session,
    job_id: str,
) -> IngestionJob:
    """Change a received ingestion job to running."""

    ingestion_job = get_ingestion_job(database_session, job_id)

    if ingestion_job is None:
        raise ValueError(f"Ingestion job {job_id} does not exist")

    ingestion_job.status = "running"
    ingestion_job.started_at = datetime.now(timezone.utc)
    ingestion_job.error_message = None

    return _commit_and_refresh(database_session, ingestion_job)


def save_accepted_records(
    database_session: Session,
    job_id: str,
    records: list[dict[str, Any]],
) -> list[AcceptedRecord]:
    """Store rows accepted by Ravi's validation component."""

    normalised_job_id = _normalise_job_id(job_id)

    if database_session.get(IngestionJob, normalised_job_id) is None:
        raise ValueError(
            f"Ingestion job {normalised_job_id} does not exist"
        )

    accepted_rows: list[AcceptedRecord] = []

    for record in records:
        row_number = record.get("row_number")
        record_data = record.get(
            "record_data",
            record.get("record"),
        )

        if not isinstance(row_number, int) or row_number < 1:
            raise ValueError(
                "Each accepted record requires a positive row_number"
            )

        if not isinstance(record_data, dict):
            raise TypeError(
                "Each accepted record requires record_data"
            )

        accepted_rows.append(
            AcceptedRecord(
                job_id=normalised_job_id,
                row_number=row_number,
                record_data=record_data,
            )
        )

    try:
        database_session.add_all(accepted_rows)
        database_session.commit()

        for accepted_row in accepted_rows:
            database_session.refresh(accepted_row)

        return accepted_rows
    except Exception:
        database_session.rollback()
        raise


def save_rejected_records(
    database_session: Session,
    job_id: str,
    records: list[dict[str, Any]],
) -> list[RejectedRecord]:
    """Store rows rejected by Ravi's validation component."""

    normalised_job_id = _normalise_job_id(job_id)

    if database_session.get(IngestionJob, normalised_job_id) is None:
        raise ValueError(
            f"Ingestion job {normalised_job_id} does not exist"
        )

    rejected_rows: list[RejectedRecord] = []

    for record in records:
        row_number = record.get("row_number")
        record_data = record.get(
            "record_data",
            record.get("record"),
        )
        error_reason = record.get("error_reason")

        if error_reason is None:
            errors = record.get("errors")

            if isinstance(errors, list):
                error_reason = "; ".join(
                    str(error) for error in errors
                )

        if not isinstance(row_number, int) or row_number < 1:
            raise ValueError(
                "Each rejected record requires a positive row_number"
            )

        if not isinstance(record_data, dict):
            raise TypeError(
                "Each rejected record requires record_data"
            )

        if not error_reason or not str(error_reason).strip():
            raise ValueError(
                "Each rejected record requires an error reason"
            )

        rejected_rows.append(
            RejectedRecord(
                job_id=normalised_job_id,
                row_number=row_number,
                record_data=record_data,
                error_reason=str(error_reason).strip(),
            )
        )

    try:
        database_session.add_all(rejected_rows)
        database_session.commit()

        for rejected_row in rejected_rows:
            database_session.refresh(rejected_row)

        return rejected_rows
    except Exception:
        database_session.rollback()
        raise


def complete_job(
    database_session: Session,
    job_id: str,
    total_records: int,
    accepted_count: int,
    rejected_count: int,
    accepted_output_location: str | None = None,
    rejected_output_location: str | None = None,
    status: str = "completed",
    skipped_count: int = 0,
) -> IngestionJob:
    """
    Mark an ingestion job as completed and store its
    summary and optional result-object locations in one
    database transaction.
    """
    cleaned_status = str(
        status
    ).strip().lower()

    if cleaned_status not in {
        "completed",
        "completed_with_errors",
    }:
        raise ValueError(
            "Completed job status must be "
            "completed or completed_with_errors"
        )

    if min(
        total_records,
        accepted_count,
        rejected_count,
        skipped_count,
    ) < 0:
        raise ValueError(
            "Record counts cannot be negative"
        )

    if (
        accepted_count + rejected_count + skipped_count
        != total_records
    ):
        raise ValueError(
            "Accepted, rejected and skipped counts must "
            "equal total_records"
        )

    cleaned_accepted_location = None

    if accepted_output_location is not None:
        cleaned_accepted_location = str(
            accepted_output_location
        ).strip()

        if not cleaned_accepted_location:
            raise ValueError(
                "accepted_output_location "
                "cannot be empty"
            )

    cleaned_rejected_location = None

    if rejected_output_location is not None:
        cleaned_rejected_location = str(
            rejected_output_location
        ).strip()

        if not cleaned_rejected_location:
            raise ValueError(
                "rejected_output_location "
                "cannot be empty"
            )

    ingestion_job = get_ingestion_job(
        database_session,
        job_id,
    )

    if ingestion_job is None:
        raise ValueError(
            f"Ingestion job {job_id} does not exist"
        )

    ingestion_job.status = cleaned_status
    ingestion_job.total_records = total_records
    ingestion_job.accepted_records = (
        accepted_count
    )
    ingestion_job.rejected_records = (
        rejected_count
    )
    ingestion_job.skipped_records = skipped_count
    ingestion_job.completed_at = datetime.now(
        timezone.utc
    )
    ingestion_job.error_message = None

    if cleaned_accepted_location is not None:
        ingestion_job.accepted_output_location = (
            cleaned_accepted_location
        )

    if cleaned_rejected_location is not None:
        ingestion_job.rejected_output_location = (
            cleaned_rejected_location
        )

    return _commit_and_refresh(
        database_session,
        ingestion_job,
    )



def fail_job(
    database_session: Session,
    job_id: str,
    error_message: str,
) -> IngestionJob:
    """
    Mark an ingestion job as failed while preserving
    atomically committed batches and checkpoints.

    Previously committed records must remain available
    for auditing and checkpoint-based retry.
    """

    if not error_message.strip():
        raise ValueError(
            "error_message cannot be empty"
        )

    normalised_job_id = _normalise_job_id(
        job_id
    )

    ingestion_job = database_session.get(
        IngestionJob,
        normalised_job_id,
    )

    if ingestion_job is None:
        raise ValueError(
            f"Ingestion job {job_id} does not exist"
        )

    ingestion_job.status = "failed"
    ingestion_job.completed_at = datetime.now(
        timezone.utc
    )
    ingestion_job.error_message = (
        error_message.strip()
    )

    return _commit_and_refresh(
        database_session,
        ingestion_job,
    )
