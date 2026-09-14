from pathlib import Path
from uuid import uuid4

from sqlalchemy.orm import Session

from app.services.database_service import (
    create_dataset,
    create_file_asset,
    create_ingestion_job,
    fail_job,
)
from app.services.provenance_service import (
    attach_file_provenance,
    create_dataset_version,
)
from app.tasks.ingestion_tasks import (
    process_ingestion_job,
)


SUPPORTED_SOURCE_FORMATS = {
    ".csv": "csv",
    ".json": "json",
    ".ndjson": "ndjson",
}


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


def create_and_queue_ingestion(
    database_session: Session,
    original_filename: str,
    stored_filename: str,
    file_size: int,
    checksum_sha256: str,
) -> str:
    job_id = str(uuid4())

    source_format = _get_source_format(
        original_filename
    )

    parser_version = (
        f"{source_format}-v1"
    )

    dataset_name = (
        Path(original_filename).stem.strip()
        or "Uploaded Dataset"
    )

    dataset = create_dataset(
        database_session=database_session,
        name=dataset_name,
        description=(
            "Automatically created from "
            "an uploaded file"
        ),
    )

    file_asset = create_file_asset(
        database_session=database_session,
        dataset_id=dataset.id,
        original_filename=original_filename,
        stored_filename=stored_filename,
        file_size=file_size,
        checksum_sha256=checksum_sha256,
    )

    dataset_version = create_dataset_version(
        database_session=database_session,
        dataset_id=dataset.id,
        checksum_sha256=checksum_sha256,
    )

    attach_file_provenance(
        database_session=database_session,
        file_id=file_asset.id,
        dataset_version_id=(
            dataset_version.id
        ),
        source_format=source_format,
        parser_version=parser_version,
        storage_reference=stored_filename,
    )

    create_ingestion_job(
        database_session=database_session,
        job_id=job_id,
        file_id=file_asset.id,
        status="queued",
    )

    try:
        process_ingestion_job.delay(
            job_id
        )

    except Exception:
        fail_job(
            database_session=database_session,
            job_id=job_id,
            error_message=(
                "Queue submission failed"
            ),
        )

        raise

    return job_id