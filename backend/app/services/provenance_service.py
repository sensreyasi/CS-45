from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.database_models import (
    Dataset,
    DatasetVersion,
    FileAsset,
    IngestionJob,
)


VALID_SOURCE_FORMATS = {
    "csv",
    "json",
    "ndjson",
}


def _normalise_job_id(job_id: str) -> str:
    """Validate and normalise an ingestion-job UUID."""

    try:
        return str(UUID(str(job_id)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError("job_id must be a valid UUID") from exc


def _normalise_checksum(checksum_sha256: str) -> str:
    """Validate and normalise a SHA-256 checksum."""

    cleaned_checksum = str(checksum_sha256).strip().lower()

    if len(cleaned_checksum) != 64:
        raise ValueError(
            "checksum_sha256 must contain exactly 64 characters"
        )

    try:
        int(cleaned_checksum, 16)
    except ValueError as exc:
        raise ValueError(
            "checksum_sha256 must be hexadecimal"
        ) from exc

    return cleaned_checksum


def _normalise_source_format(source_format: str) -> str:
    """Return a supported lowercase source-format label."""

    cleaned_format = str(source_format).strip().lower()

    if cleaned_format not in VALID_SOURCE_FORMATS:
        raise ValueError(
            f"Unsupported source format: {source_format}"
        )

    return cleaned_format


def _commit_and_refresh(
    database_session: Session,
    database_object,
):
    """Commit one database object with automatic rollback."""

    try:
        database_session.add(database_object)
        database_session.commit()
        database_session.refresh(database_object)
        return database_object
    except Exception:
        database_session.rollback()
        raise


def create_dataset_version(
    database_session: Session,
    dataset_id: int,
    checksum_sha256: str,
    version_number: int | None = None,
) -> DatasetVersion:
    """
    Create or retrieve a dataset version.

    Repeating the same dataset and checksum returns the existing
    version instead of creating a duplicate version.
    """

    dataset = database_session.get(Dataset, dataset_id)

    if dataset is None:
        raise ValueError(f"Dataset {dataset_id} does not exist")

    cleaned_checksum = _normalise_checksum(checksum_sha256)

    existing_checksum_version = database_session.scalar(
        select(DatasetVersion).where(
            DatasetVersion.dataset_id == dataset_id,
            DatasetVersion.checksum_sha256 == cleaned_checksum,
        )
    )

    if existing_checksum_version is not None:
        return existing_checksum_version

    if version_number is None:
        latest_version_number = database_session.scalar(
            select(
                func.max(DatasetVersion.version_number)
            ).where(
                DatasetVersion.dataset_id == dataset_id
            )
        )

        version_number = (
            int(latest_version_number or 0) + 1
        )

    if not isinstance(version_number, int) or version_number < 1:
        raise ValueError(
            "version_number must be a positive integer"
        )

    existing_number = database_session.scalar(
        select(DatasetVersion).where(
            DatasetVersion.dataset_id == dataset_id,
            DatasetVersion.version_number == version_number,
        )
    )

    if existing_number is not None:
        raise ValueError(
            (
                f"Dataset {dataset_id} already has "
                f"version {version_number}"
            )
        )

    dataset_version = DatasetVersion(
        dataset_id=dataset_id,
        version_number=version_number,
        checksum_sha256=cleaned_checksum,
    )

    return _commit_and_refresh(
        database_session,
        dataset_version,
    )


def list_dataset_versions(
    database_session: Session,
    dataset_id: int,
) -> list[DatasetVersion]:
    """Return a dataset's versions in numerical order."""

    dataset = database_session.get(Dataset, dataset_id)

    if dataset is None:
        raise ValueError(f"Dataset {dataset_id} does not exist")

    return list(
        database_session.scalars(
            select(DatasetVersion)
            .where(
                DatasetVersion.dataset_id == dataset_id
            )
            .order_by(
                DatasetVersion.version_number.asc()
            )
        ).all()
    )


def attach_file_provenance(
    database_session: Session,
    file_id: int,
    dataset_version_id: int,
    source_format: str,
    parser_version: str,
    storage_reference: str | None = None,
) -> FileAsset:
    """
    Connect a source file to its dataset version and parser.

    The existing stored_filename column is retained as the safe
    object-storage reference for backward compatibility.
    """

    file_asset = database_session.get(FileAsset, file_id)

    if file_asset is None:
        raise ValueError(f"File asset {file_id} does not exist")

    dataset_version = database_session.get(
        DatasetVersion,
        dataset_version_id,
    )

    if dataset_version is None:
        raise ValueError(
            f"Dataset version {dataset_version_id} does not exist"
        )

    if dataset_version.dataset_id != file_asset.dataset_id:
        raise ValueError(
            "File asset and dataset version belong to "
            "different datasets"
        )

    if (
        dataset_version.checksum_sha256
        != file_asset.checksum_sha256
    ):
        raise ValueError(
            "File checksum does not match the dataset version"
        )

    cleaned_format = _normalise_source_format(source_format)
    cleaned_parser_version = str(parser_version).strip()

    if not cleaned_parser_version:
        raise ValueError("parser_version cannot be empty")

    if storage_reference is not None:
        cleaned_storage_reference = str(
            storage_reference
        ).strip()

        if not cleaned_storage_reference:
            raise ValueError(
                "storage_reference cannot be empty"
            )

        file_asset.stored_filename = (
            cleaned_storage_reference
        )

    file_asset.dataset_version_id = dataset_version.id
    file_asset.source_format = cleaned_format
    file_asset.parser_version = cleaned_parser_version

    return _commit_and_refresh(
        database_session,
        file_asset,
    )


def get_ingestion_provenance(
    database_session: Session,
    job_id: str,
) -> dict[str, Any]:
    """
    Return traceability information for one ingestion job.

    This does not expose database credentials, local host paths,
    raw records or object-storage secrets.
    """

    normalised_job_id = _normalise_job_id(job_id)

    ingestion_job = database_session.get(
        IngestionJob,
        normalised_job_id,
    )

    if ingestion_job is None:
        raise ValueError(
            f"Ingestion job {normalised_job_id} does not exist"
        )

    file_asset = ingestion_job.file_asset
    dataset = file_asset.dataset
    dataset_version = file_asset.dataset_version

    return {
        "dataset_id": dataset.id,
        "dataset_name": dataset.name,
        "dataset_owner": dataset.owner,
        "dataset_version_id": (
            dataset_version.id
            if dataset_version is not None
            else None
        ),
        "dataset_version": (
            dataset_version.version_number
            if dataset_version is not None
            else None
        ),
        "job_id": str(ingestion_job.job_id),
        "source_file_id": file_asset.id,
        "original_filename": file_asset.original_filename,
        "checksum_sha256": file_asset.checksum_sha256,
        "source_format": file_asset.source_format,
        "parser_version": file_asset.parser_version,
        "storage_reference": file_asset.stored_filename,
        "uploaded_at": file_asset.uploaded_at,
        "validation_config": dict(
            ingestion_job.validation_config or {}
        ),
        "status": ingestion_job.status,
        "processed_records": (
            ingestion_job.processed_records
        ),
        "accepted_records": (
            ingestion_job.accepted_records
        ),
        "rejected_records": (
            ingestion_job.rejected_records
        ),
        "error_count": ingestion_job.error_count,
        "accepted_output_location": (
            ingestion_job.accepted_output_location
        ),
        "rejected_output_location": (
            ingestion_job.rejected_output_location
        ),
    }
