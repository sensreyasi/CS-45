from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database.connection import engine
from app.models.database_models import FileAsset, IngestionJob

from app.schemas.validation_config import (
    default_scientific_validation_config,
)
from app.services.database_service import (
    create_dataset,
    create_file_asset,
    create_ingestion_job,
    fail_job,
)
from app.services.ingestion_service import (
    _cleanup_created_metadata,
    _find_completed_duplicate_job,
    _find_dataset_version,
    _find_existing_dataset,
)
from app.services.provenance_service import (
    attach_file_provenance,
    create_dataset_version,
)
from app.services.secure_intake_service import (
    StorageBackend,
)
from app.tasks.ingestion_tasks import (
    process_ingestion_job,
)


SUPPORTED_SOURCE_FORMATS = {
    ".csv": "csv",
    ".json": "json",
    ".ndjson": "ndjson",
}

class IngestionQueueError(RuntimeError):
    """Raised when a queued ingestion cannot reach Celery."""

@dataclass(frozen=True)
class QueueIngestionResult:
    job_id: str
    status: str
    duplicate: bool = False


def _get_source_format(
    original_filename: str,
) -> str:
    extension = Path(
        original_filename
    ).suffix.lower()

    source_format = (
        SUPPORTED_SOURCE_FORMATS.get(
            extension
        )
    )

    if source_format is None:
        raise ValueError(
            "Unsupported ingestion source format"
        )

    return source_format


def _delete_raw_object(
    storage_service: StorageBackend | None,
    storage_reference: str,
) -> None:
    if (
        storage_service is None
        or not storage_reference
    ):
        return

    storage_service.delete_object(
        storage_reference
    )


@contextmanager
def _duplicate_upload_lock(
    dataset_name: str,
    checksum_sha256: str,
):
    """Serialize identical async intake before looking up or creating a job.

    The lock uses a dedicated PostgreSQL transaction, because the metadata
    service commits on the upload's ordinary database session several times.
    It is released on successful queue submission and on every error path.
    """
    normalized_name = " ".join(
        dataset_name.strip().lower().split()
    )
    lock_material = (
        "cs45-async-intake:v1\0"
        + normalized_name
        + "\0"
        + checksum_sha256.strip().lower()
    ).encode("utf-8")
    lock_key = int.from_bytes(
        sha256(lock_material).digest()[:8],
        byteorder="big",
        signed=True,
    )

    with engine.connect() as connection:
        connection.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": lock_key},
        )
        try:
            yield
        finally:
            connection.rollback()


def _find_pending_duplicate_job(
    database_session: Session,
    dataset_id: int,
    checksum_sha256: str,
) -> IngestionJob | None:
    """Reuse jobs already queued or executing the same dataset and bytes."""
    return database_session.scalars(
        select(IngestionJob)
        .join(
            FileAsset,
            IngestionJob.file_id == FileAsset.id,
        )
        .where(
            FileAsset.dataset_id == dataset_id,
            FileAsset.checksum_sha256 == checksum_sha256,
            IngestionJob.status.in_(
                ("received", "queued", "running", "processing")
            ),
        )
        .order_by(
            FileAsset.uploaded_at.asc(),
            FileAsset.id.asc(),
        )
    ).first()


def create_and_queue_ingestion(
    database_session: Session,
    original_filename: str,
    stored_filename: str,
    file_size: int,
    checksum_sha256: str,
    validation_config: (
        dict[str, Any] | None
    ) = None,
    storage_service: (
        StorageBackend | None
    ) = None,
) -> QueueIngestionResult:
    filename = Path(
        original_filename.replace("\\", "/")
    ).name

    source_format = _get_source_format(
        filename
    )

    dataset_name = (
        Path(filename).stem.strip()
        or "Uploaded Dataset"
    )

    effective_validation_config = (
        validation_config
        or default_scientific_validation_config()
        .model_dump(mode="json")
    )

    with _duplicate_upload_lock(dataset_name, checksum_sha256):
        return _create_and_queue_ingestion_locked(
            database_session=database_session,
            filename=filename,
            dataset_name=dataset_name,
            source_format=source_format,
            stored_filename=stored_filename,
            file_size=file_size,
            checksum_sha256=checksum_sha256,
            effective_validation_config=effective_validation_config,
            storage_service=storage_service,
        )


def _create_and_queue_ingestion_locked(
    database_session: Session,
    filename: str,
    dataset_name: str,
    source_format: str,
    stored_filename: str,
    file_size: int,
    checksum_sha256: str,
    effective_validation_config: dict[str, Any],
    storage_service: StorageBackend | None,
) -> QueueIngestionResult:
    dataset = _find_existing_dataset(
        database_session=database_session,
        dataset_name=dataset_name,
    )

    if dataset is not None:
        existing_job = (
            _find_completed_duplicate_job(
                database_session=(
                    database_session
                ),
                dataset_id=dataset.id,
                checksum_sha256=(
                    checksum_sha256
                ),
            )
        )

        if existing_job is None:
            existing_job = _find_pending_duplicate_job(
                database_session=database_session,
                dataset_id=dataset.id,
                checksum_sha256=checksum_sha256,
            )

        if existing_job is not None:
            _delete_raw_object(
                storage_service=storage_service,
                storage_reference=stored_filename,
            )

            return QueueIngestionResult(
                job_id=str(existing_job.job_id),
                status=existing_job.status,
                duplicate=True,
            )

    job_id = str(uuid4())

    dataset_created = False
    dataset_id = (
        dataset.id
        if dataset is not None
        else None
    )
    dataset_version_id = None
    dataset_version_created = False
    file_asset_id = None

    try:
        if dataset is None:
            dataset = create_dataset(
                database_session=database_session,
                name=dataset_name,
                description=(
                    "Automatically created from "
                    f"an uploaded "
                    f"{source_format.upper()} file"
                ),
            )

            dataset_created = True
            dataset_id = dataset.id

        existing_version = (
            _find_dataset_version(
                database_session=(
                    database_session
                ),
                dataset_id=dataset.id,
                checksum_sha256=(
                    checksum_sha256
                ),
            )
        )

        dataset_version = (
            create_dataset_version(
                database_session=(
                    database_session
                ),
                dataset_id=dataset.id,
                checksum_sha256=(
                    checksum_sha256
                ),
            )
        )

        dataset_version_id = (
            dataset_version.id
        )
        dataset_version_created = (
            existing_version is None
        )

        file_asset = create_file_asset(
            database_session=database_session,
            dataset_id=dataset.id,
            original_filename=filename,
            stored_filename=stored_filename,
            file_size=file_size,
            checksum_sha256=checksum_sha256,
        )

        file_asset_id = file_asset.id

        attach_file_provenance(
            database_session=database_session,
            file_id=file_asset.id,
            dataset_version_id=(
                dataset_version.id
            ),
            source_format=source_format,
            parser_version=(
                f"{source_format}-v1"
            ),
            storage_reference=stored_filename,
        )

        create_ingestion_job(
            database_session=database_session,
            job_id=job_id,
            file_id=file_asset.id,
            status="queued",
            validation_config=(
                effective_validation_config
            ),
        )

    except Exception:
        _cleanup_created_metadata(
            database_session=database_session,
            dataset_id=dataset_id,
            dataset_created=dataset_created,
            dataset_version_id=dataset_version_id,
            dataset_version_created=(
                dataset_version_created
            ),
            file_asset_id=file_asset_id,
        )

        # Raw storage happens before database setup.
        # Therefore it must be removed even when setup
        # fails before any database metadata is created.
        try:
            _delete_raw_object(
                storage_service=storage_service,
                storage_reference=stored_filename,
            )
        except Exception:
            pass

        raise

    try:
        process_ingestion_job.delay(
            job_id
        )

    except Exception as error:
        fail_job(
            database_session=database_session,
            job_id=job_id,
            error_message=(
                "Queue submission failed"
            ),
        )

        # Keep the raw object so the failed job can
        # be retried after the broker recovers.
        error_message = (
            str(error).strip()
            or "Queue submission failed"
        )

        raise IngestionQueueError(
            error_message
        ) from error

    return QueueIngestionResult(
        job_id=job_id,
        status="queued",
    )
