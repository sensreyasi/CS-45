from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.database_models import (
    Dataset,
    DatasetVersion,
    FileAsset,
    IngestionJob,
)
from app.schemas.ingestion import IngestionResponse
from app.services.csv_parser import process_csv
from app.services.database_service import (
    complete_job,
    create_dataset,
    create_file_asset,
    create_ingestion_job,
    fail_job,
    save_accepted_records,
    save_rejected_records,
    start_job,
)
from app.services.json_ndjson_parser import (
    process_json,
    process_ndjson,
)
from app.services.provenance_service import (
    attach_file_provenance,
    create_dataset_version,
)
from app.services.record_validator import (
    validate_record,
    validate_required_columns,
)
from app.services.secure_intake_service import (
    StorageBackend,
    store_secure_raw_upload,
)


def _normalise_dataset_name(
    dataset_name: str,
) -> str:
    """Normalise a logical dataset name for comparison."""

    return " ".join(
        dataset_name.strip().lower().split()
    )


def _find_existing_dataset(
    database_session: Session,
    dataset_name: str,
) -> Dataset | None:
    """Find an existing logical dataset by normalised name."""

    normalised_name = _normalise_dataset_name(
        dataset_name
    )

    datasets = database_session.scalars(
        select(Dataset).order_by(
            Dataset.id.asc()
        )
    ).all()

    for dataset in datasets:
        if (
            _normalise_dataset_name(dataset.name)
            == normalised_name
        ):
            return dataset

    return None


def _find_completed_duplicate_job(
    database_session: Session,
    dataset_id: int,
    checksum_sha256: str,
) -> IngestionJob | None:
    """
    Find a completed ingestion job for the same
    logical dataset and checksum.
    """

    return database_session.scalars(
        select(IngestionJob)
        .join(
            FileAsset,
            IngestionJob.file_id == FileAsset.id,
        )
        .where(
            FileAsset.dataset_id == dataset_id,
            FileAsset.checksum_sha256
            == checksum_sha256,
            IngestionJob.status.in_(
                (
                    "completed",
                    "completed_with_errors",
                )
            ),
        )
        .order_by(
            FileAsset.uploaded_at.asc(),
            FileAsset.id.asc(),
        )
    ).first()


def _find_dataset_version(
    database_session: Session,
    dataset_id: int,
    checksum_sha256: str,
) -> DatasetVersion | None:
    """Find a persisted version with the same checksum."""

    return database_session.scalar(
        select(DatasetVersion).where(
            DatasetVersion.dataset_id == dataset_id,
            DatasetVersion.checksum_sha256
            == checksum_sha256,
        )
    )


def _cleanup_created_metadata(
    database_session: Session,
    dataset_id: int | None,
    dataset_created: bool,
    dataset_version_id: int | None,
    dataset_version_created: bool,
    file_asset_id: int | None,
) -> bool:
    """
    Remove metadata created by an unsuccessful setup.

    Existing datasets and existing versions are preserved.
    """

    try:
        database_session.rollback()

        if dataset_created and dataset_id is not None:
            stored_dataset = database_session.get(
                Dataset,
                dataset_id,
            )

            if stored_dataset is not None:
                database_session.delete(
                    stored_dataset
                )

        else:
            if file_asset_id is not None:
                stored_file = database_session.get(
                    FileAsset,
                    file_asset_id,
                )

                if stored_file is not None:
                    database_session.delete(
                        stored_file
                    )
                    database_session.flush()

            if (
                dataset_version_created
                and dataset_version_id is not None
            ):
                stored_version = database_session.get(
                    DatasetVersion,
                    dataset_version_id,
                )

                if stored_version is not None:
                    database_session.delete(
                        stored_version
                    )

        database_session.commit()
        return True

    except Exception:
        database_session.rollback()
        return False


async def process_upload(
    file: UploadFile,
    database_session: Session,
    upload_metadata: dict[str, Any] | None = None,
    storage_service: StorageBackend | None = None,
) -> IngestionResponse:
    job_id = str(uuid4())

    raw_filename = file.filename or "uploaded.csv"

    filename = Path(
        raw_filename.replace("\\", "/")
    ).name

    content = await file.read()

    source_format = ""

    if upload_metadata is not None:
        source_format = str(
            upload_metadata.get("source_format") or ""
        ).lower()

    if not source_format:
        extension = Path(filename).suffix.lower()

        source_format = {
            ".csv": "csv",
            ".json": "json",
            ".ndjson": "ndjson",
        }.get(extension, "")

    if source_format == "csv":
        result = process_csv(
            content=content,
            filename=filename,
            validator=validate_record,
        )

    elif source_format == "json":
        result = process_json(
            content=content,
            filename=filename,
            validator=validate_record,
        )

    elif source_format == "ndjson":
        result = process_ndjson(
            content=content,
            filename=filename,
            validator=validate_record,
        )

    else:
        raise ValueError(
            "Unsupported ingestion source format."
        )

    validate_required_columns(
        result["metadata"]["columns"]
    )

    dataset_name = (
        Path(filename).stem.strip()
        or "Uploaded Dataset"
    )

    checksum_sha256 = sha256(
        content
    ).hexdigest()

    if upload_metadata is not None:
        checksum_sha256 = str(
            upload_metadata.get("sha256")
            or checksum_sha256
        ).lower()

    dataset = _find_existing_dataset(
        database_session=database_session,
        dataset_name=dataset_name,
    )

    if dataset is not None:
        existing_job = _find_completed_duplicate_job(
            database_session=database_session,
            dataset_id=dataset.id,
            checksum_sha256=checksum_sha256,
        )

        if existing_job is not None:
            return IngestionResponse(
                job_id=str(existing_job.job_id),
                filename=filename,
                status=existing_job.status,
                total_records=(
                    existing_job.total_records or 0
                ),
                accepted_records=(
                    existing_job.accepted_records or 0
                ),
                rejected_records=(
                    existing_job.rejected_records or 0
                ),
            )

    stored_filename = f"{job_id}_{filename}"

    if storage_service is not None:
        storage_metadata = await store_secure_raw_upload(
            file=file,
            storage_service=storage_service,
        )

        stored_checksum = str(
            storage_metadata["sha256"]
        ).lower()

        if stored_checksum != checksum_sha256:
            raise RuntimeError(
                "Stored object checksum does not match "
                "validated upload checksum."
            )

        stored_filename = str(
            storage_metadata["storage_key"]
        )

    elif upload_metadata is not None:
        stored_filename = str(
            upload_metadata.get("safe_filename")
            or stored_filename
        )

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
                    "Automatically created from an uploaded "
                    f"{source_format.upper()} file"
                ),
            )

            dataset_created = True
            dataset_id = dataset.id

        existing_version = _find_dataset_version(
            database_session=database_session,
            dataset_id=dataset.id,
            checksum_sha256=checksum_sha256,
        )

        dataset_version = create_dataset_version(
            database_session=database_session,
            dataset_id=dataset.id,
            checksum_sha256=checksum_sha256,
        )

        dataset_version_id = dataset_version.id
        dataset_version_created = (
            existing_version is None
        )

        file_asset = create_file_asset(
            database_session=database_session,
            dataset_id=dataset.id,
            original_filename=filename,
            stored_filename=stored_filename,
            file_size=len(content),
            checksum_sha256=checksum_sha256,
        )

        file_asset_id = file_asset.id

        file_asset = attach_file_provenance(
            database_session=database_session,
            file_id=file_asset.id,
            dataset_version_id=dataset_version.id,
            source_format=source_format,
            parser_version=f"{source_format}-v1",
            storage_reference=stored_filename,
        )

        create_ingestion_job(
            database_session=database_session,
            job_id=job_id,
            file_id=file_asset.id,
            status="received",
        )

    except Exception:
        metadata_cleaned = _cleanup_created_metadata(
            database_session=database_session,
            dataset_id=dataset_id,
            dataset_created=dataset_created,
            dataset_version_id=dataset_version_id,
            dataset_version_created=(
                dataset_version_created
            ),
            file_asset_id=file_asset_id,
        )

        if (
            metadata_cleaned
            and storage_service is not None
            and stored_filename.startswith("raw/")
        ):
            try:
                storage_service.delete_object(
                    stored_filename
                )
            except Exception:
                # Preserve the original database failure.
                pass

        raise

    try:
        start_job(
            database_session=database_session,
            job_id=job_id,
        )

        save_accepted_records(
            database_session=database_session,
            job_id=job_id,
            records=result["accepted_records"],
        )

        save_rejected_records(
            database_session=database_session,
            job_id=job_id,
            records=result["rejected_records"],
        )

        complete_job(
            database_session=database_session,
            job_id=job_id,
            total_records=result["total_records"],
            accepted_count=result["accepted_count"],
            rejected_count=result["rejected_count"],
        )

    except Exception as error:
        error_message = (
            str(error).strip()
            or error.__class__.__name__
        )

        try:
            fail_job(
                database_session=database_session,
                job_id=job_id,
                error_message=error_message,
            )
        except Exception:
            pass

        raise

    return IngestionResponse(
        job_id=job_id,
        filename=filename,
        status="completed",
        total_records=result["total_records"],
        accepted_records=result["accepted_count"],
        rejected_records=result["rejected_count"],
    )
