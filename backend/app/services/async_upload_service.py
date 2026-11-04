import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.authorization_contract import DatasetScopeReader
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
from app.services.dataset_scoped_duplicate_service import (
    find_reusable_duplicate_in_owner_scope,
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
from app.services.runtime_audit_service import (
    INGESTION_QUEUED,
    emit_ingestion_audit_event,
)
from app.services.schema_configuration_audit_service import (
    SCHEMA_CONFIGURATION_SELECTED,
    emit_schema_configuration_audit_event,
)
from app.services.secure_intake_service import (
    StorageBackend,
)
from app.services.target_profile_contract import (
    TargetProfileJobBinder,
)
from app.services.upload_lock_service import (
    PostgresScopedUploadLock,
)
from app.tasks.ingestion_tasks import (
    process_ingestion_job,
)

logger = logging.getLogger(__name__)

SUPPORTED_SOURCE_FORMATS = {
    ".csv": "csv",
    ".tsv": "tsv",
    ".json": "json",
    ".ndjson": "ndjson",
}

class IngestionQueueError(RuntimeError):
    """Raised when a queued ingestion cannot reach Celery."""


class UploadLockUnavailableError(RuntimeError):
    """Raised when an upload scope lock cannot be acquired."""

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


def _find_reusable_file_asset(
    *,
    database_session: Session,
    dataset_id: int,
    checksum_sha256: str,
    source_format: str,
) -> FileAsset | None:
    """Find an existing raw file inside the same dataset scope."""

    return database_session.scalars(
        select(FileAsset)
        .where(
            FileAsset.dataset_id == dataset_id,
            FileAsset.checksum_sha256 == checksum_sha256,
            FileAsset.source_format == source_format,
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
    schema_configuration_version_id: (
        UUID | str | None
    ) = None,
    target_profile_version_id: (
        UUID | str | None
    ) = None,
    target_profile_binder: (
        TargetProfileJobBinder | None
    ) = None,
    storage_service: (
        StorageBackend | None
    ) = None,
    subject: str | None = None,
    scope_reader: DatasetScopeReader | None = None,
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

    if (
        (subject is None)
        != (scope_reader is None)
    ):
        raise ValueError(
            "subject and scope_reader must be "
            "provided together"
        )

    existing_job = None

    if (
        subject is not None
        and scope_reader is not None
    ):
        scoped_result = (
            find_reusable_duplicate_in_owner_scope(
                database_session=database_session,
                dataset_name=dataset_name,
                checksum_sha256=checksum_sha256,
                subject=subject,
                scope_reader=scope_reader,
                schema_configuration_version_id=(
                    schema_configuration_version_id
                ),
                target_profile_version_id=(
                    target_profile_version_id
                ),
            )
        )

        dataset = scoped_result.dataset
        existing_job = scoped_result.completed_job

    else:
        dataset = _find_existing_dataset(
            database_session=database_session,
            dataset_name=dataset_name,
        )

        if (
            dataset is not None
            and schema_configuration_version_id
            is None
            and target_profile_version_id
            is None
        ):
            existing_job = (
                _find_completed_duplicate_job(
                    database_session=database_session,
                    dataset_id=dataset.id,
                    checksum_sha256=checksum_sha256,
                )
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
            dataset_kwargs = {
                "database_session": database_session,
                "name": dataset_name,
                "description": (
                    "Automatically created from "
                    f"an uploaded "
                    f"{source_format.upper()} file"
                ),
            }

            if subject is not None:
                dataset_kwargs[
                    "owner_sub"
                ] = subject

            dataset = create_dataset(
                **dataset_kwargs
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

        existing_file_asset = _find_reusable_file_asset(
            database_session=database_session,
            dataset_id=dataset.id,
            checksum_sha256=checksum_sha256,
            source_format=source_format,
        )

        if existing_file_asset is not None:
            # The API has already stored this request's raw upload.
            # Remove only that newly stored object and reuse the
            # existing scope-safe FileAsset/raw object.
            _delete_raw_object(
                storage_service=storage_service,
                storage_reference=stored_filename,
            )
            file_asset = existing_file_asset

        else:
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
            status=(
                "received"
                if target_profile_version_id is not None
                else "queued"
            ),
            validation_config=(
                effective_validation_config
            ),
            schema_configuration_version_id=(
                schema_configuration_version_id
            ),
        )

        if target_profile_version_id is not None:
            if target_profile_binder is None:
                raise ValueError(
                    "target_profile_binder is required when "
                    "target_profile_version_id is selected"
                )

            target_profile_binder.bind_job_version(
                job_id,
                target_profile_version_id,
            )

            ingestion_job = database_session.get(
                IngestionJob,
                job_id,
            )
            if ingestion_job is None:
                raise ValueError(
                    "Ingestion job disappeared before queueing"
                )

            ingestion_job.status = "queued"
            database_session.add(ingestion_job)
            database_session.commit()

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
            # Cleanup must not hide the original ingestion failure.
            logger.exception(
                "Failed to remove raw upload during cleanup"
            )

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

    emit_ingestion_audit_event(
        database_session=database_session,
        job_id=job_id,
        action=INGESTION_QUEUED,
        actor=subject,
        event_details={
            "source_format": source_format,
            "schema_configuration_version_id": (
                str(schema_configuration_version_id)
                if schema_configuration_version_id
                is not None
                else None
            ),
            "target_profile_version_id": (
                str(target_profile_version_id)
                if target_profile_version_id is not None
                else None
            ),
        },
    )

    if schema_configuration_version_id is not None:
        emit_schema_configuration_audit_event(
            database_session=database_session,
            action=SCHEMA_CONFIGURATION_SELECTED,
            actor=subject,
            configuration_version_id=(
                schema_configuration_version_id
            ),
            job_id=job_id,
            event_details={
                "source_format": source_format,
            },
        )

    return QueueIngestionResult(
        job_id=job_id,
        status="queued",
    )


async def create_and_queue_ingestion_scoped(
    *,
    database_session: Session,
    original_filename: str,
    stored_filename: str,
    file_size: int,
    checksum_sha256: str,
    subject: str,
    scope_reader: DatasetScopeReader,
    validation_config: dict[str, Any] | None = None,
    schema_configuration_version_id: (
        UUID | str | None
    ) = None,
    target_profile_version_id: (
        UUID | str | None
    ) = None,
    target_profile_binder: (
        TargetProfileJobBinder | None
    ) = None,
    storage_service: StorageBackend | None = None,
) -> QueueIngestionResult:
    filename = Path(
        original_filename.replace("\\", "/")
    ).name

    dataset_name = (
        Path(filename).stem.strip()
        or "Uploaded Dataset"
    )

    try:
        lock = PostgresScopedUploadLock(
            database_session=database_session,
            subject=subject,
            dataset_name=dataset_name,
        )

        await lock.acquire()

    except BaseException as error:
        try:
            _delete_raw_object(
                storage_service,
                stored_filename,
            )
        except Exception:
            logger.exception(
                "Failed to remove raw upload after "
                "upload lock acquisition failure"
            )

        if isinstance(error, Exception):
            raise UploadLockUnavailableError(
                "Dataset upload lock is unavailable"
            ) from error

        raise

    try:
        return create_and_queue_ingestion(
            database_session=database_session,
            original_filename=original_filename,
            stored_filename=stored_filename,
            file_size=file_size,
            checksum_sha256=checksum_sha256,
            validation_config=validation_config,
            schema_configuration_version_id=(
                schema_configuration_version_id
            ),
            target_profile_version_id=(
                target_profile_version_id
            ),
            target_profile_binder=target_profile_binder,
            storage_service=storage_service,
            subject=subject,
            scope_reader=scope_reader,
        )

    finally:
        lock.release()
