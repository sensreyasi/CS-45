from pathlib import Path
from uuid import uuid4

from sqlalchemy.orm import Session

from app.services.database_service import (
    create_dataset,
    create_file_asset,
    create_ingestion_job,
    fail_job,
)
from app.tasks.ingestion_tasks import process_ingestion_job


def create_and_queue_ingestion(
    database_session: Session,
    original_filename: str,
    stored_filename: str,
    file_size: int,
    checksum_sha256: str,
) -> str:
    job_id = str(uuid4())

    dataset_name = (
        Path(original_filename).stem.strip()
        or "Uploaded Dataset"
    )

    dataset = create_dataset(
        database_session=database_session,
        name=dataset_name,
        description="Automatically created from an uploaded file",
    )

    file_asset = create_file_asset(
        database_session=database_session,
        dataset_id=dataset.id,
        original_filename=original_filename,
        stored_filename=stored_filename,
        file_size=file_size,
        checksum_sha256=checksum_sha256,
    )

    create_ingestion_job(
        database_session=database_session,
        job_id=job_id,
        file_id=file_asset.id,
        status="received",
    )

    try:
        process_ingestion_job.delay(job_id)

    except Exception:
        fail_job(
            database_session=database_session,
            job_id=job_id,
            error_message="Queue submission failed",
        )
        raise

    return job_id