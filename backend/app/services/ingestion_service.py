from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.database_models import (
    Dataset,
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
from app.services.dataset_version_service import (
    decide_dataset_version,
    normalise_dataset_key,
)
from app.services.json_ndjson_parser import (
    process_json,
    process_ndjson,
)
from app.services.postgres_dataset_version_repository import (
    PostgresDatasetVersionRepository,
)
from app.services.record_validator import (
    validate_record,
    validate_required_columns,
)
from app.services.secure_intake_service import (
    StorageBackend,
    store_secure_raw_upload,
)


def _find_completed_duplicate_job(
    database_session: Session,
    dataset_name: str,
    checksum_sha256: str,
) -> IngestionJob | None:
    """
    Find the existing completed ingestion job for
    the same logical dataset and SHA-256 checksum.
    """

    normalised_name = normalise_dataset_key(
        dataset_name
    )

    dataset_rows = database_session.execute(
        select(
            Dataset.id,
            Dataset.name,
        )
    ).all()

    matching_dataset_ids = [
        dataset_id
        for dataset_id, stored_name in dataset_rows
        if normalise_dataset_key(
            stored_name
        ) == normalised_name
    ]

    if not matching_dataset_ids:
        return None

    return database_session.scalars(
        select(IngestionJob)
        .join(
            FileAsset,
            IngestionJob.file_id == FileAsset.id,
        )
        .where(
            FileAsset.dataset_id.in_(
                matching_dataset_ids
            ),
            FileAsset.checksum_sha256
            == checksum_sha256,
            IngestionJob.status == "completed",
        )
        .order_by(
            FileAsset.uploaded_at.asc(),
            FileAsset.id.asc(),
        )
    ).first()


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

    version_repository = (
        PostgresDatasetVersionRepository(
            database_session
        )
    )

    version_decision = decide_dataset_version(
        version_repository,
        dataset_name,
        checksum_sha256,
    )

    if version_decision.duplicate:
        existing_job = _find_completed_duplicate_job(
            database_session=database_session,
            dataset_name=dataset_name,
            checksum_sha256=checksum_sha256,
        )

        if existing_job is None:
            raise RuntimeError(
                "Duplicate dataset version was detected "
                "but its completed ingestion job "
                "could not be found."
            )

        return IngestionResponse(
            job_id=str(existing_job.job_id),
            filename=filename,
            status="completed",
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

    dataset = None

    try:
        dataset = create_dataset(
            database_session=database_session,
            name=dataset_name,
            description=(
                "Automatically created from an uploaded "
                f"{source_format.upper()} file"
            ),
        )

        file_asset = create_file_asset(
            database_session=database_session,
            dataset_id=dataset.id,
            original_filename=filename,
            stored_filename=stored_filename,
            file_size=len(content),
            checksum_sha256=checksum_sha256,
        )

        create_ingestion_job(
            database_session=database_session,
            job_id=job_id,
            file_id=file_asset.id,
            status="received",
        )

    except Exception:
        metadata_cleaned = dataset is None

        if dataset is not None:
            try:
                database_session.rollback()

                stored_dataset = database_session.get(
                    Dataset,
                    dataset.id,
                )

                if stored_dataset is not None:
                    database_session.delete(
                        stored_dataset
                    )
                    database_session.commit()

                metadata_cleaned = True

            except Exception:
                database_session.rollback()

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
