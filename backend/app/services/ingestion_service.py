from hashlib import sha256
from pathlib import Path
from uuid import uuid4
from typing import Any

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.schemas.ingestion import IngestionResponse
from app.services.csv_parser import process_csv
from app.services.json_ndjson_parser import (
    process_json,
    process_ndjson,
)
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
from app.services.record_validator import (
    validate_record,
    validate_required_columns,
)


async def process_upload(
    file: UploadFile,
    database_session: Session,
    upload_metadata: dict[str, Any] | None = None,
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
        or "Uploaded CSV Dataset"
    )

    dataset = create_dataset(
        database_session=database_session,
        name=dataset_name,
        description=(
            "Automatically created from an uploaded CSV file"
        ),
    )

    stored_filename = f"{job_id}_{filename}"
    checksum_sha256 = sha256(content).hexdigest()

    if upload_metadata is not None:
        stored_filename = str(
            upload_metadata.get("safe_filename")
            or stored_filename
        )
        checksum_sha256 = str(
            upload_metadata.get("sha256")
            or checksum_sha256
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