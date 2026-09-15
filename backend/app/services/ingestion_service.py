from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from uuid import uuid4

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.schemas.ingestion import IngestionResponse
from app.schemas.validation_config import (
    default_scientific_validation_config,
)
from app.services.batch_persistence_service import (
    commit_ingestion_batch,
)
from app.services.database_service import (
    complete_job,
    create_dataset,
    create_file_asset,
    create_ingestion_job,
    fail_job,
    start_job,
)
from app.services.file_processor import process_file
from app.services.record_validator import build_validator


async def process_upload(
    file: UploadFile,
    database_session: Session,
    upload_metadata: dict[str, Any] | None = None,
) -> IngestionResponse:
    job_id = str(uuid4())

    raw_filename = (
        file.filename
        or "uploaded.csv"
    )

    filename = Path(
        raw_filename.replace("\\", "/")
    ).name

    content = await file.read()

    source_format = (
        str(
            (upload_metadata or {}).get(
                "source_format"
            )
            or Path(filename).suffix.lstrip(".")
            or "csv"
        )
        .strip()
        .lower()
    )

    dataset_name = (
        Path(filename).stem.strip()
        or "Uploaded Dataset"
    )

    dataset = create_dataset(
        database_session=database_session,
        name=dataset_name,
        description=(
            "Automatically created from an uploaded "
            f"{source_format.upper()} file"
        ),
    )

    stored_filename = (
        f"{job_id}_{filename}"
    )

    checksum_sha256 = (
        sha256(content).hexdigest()
    )

    if upload_metadata is not None:
        stored_filename = str(
            upload_metadata.get(
                "safe_filename"
            )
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

    temporary_path: Path | None = None

    try:
        start_job(
            database_session=database_session,
            job_id=job_id,
        )

        suffix = (
            f".{source_format}"
            if source_format
            else ""
        )

        with NamedTemporaryFile(
            mode="wb",
            suffix=suffix,
            delete=False,
        ) as temporary_file:
            temporary_file.write(content)

            temporary_path = Path(
                temporary_file.name
            )

        validator = build_validator(
            default_scientific_validation_config()
        )

        def batch_writer(
            writer_job_id: str,
            batch_number: int,
            accepted_records: list[
                dict[str, Any]
            ],
            rejected_records: list[
                dict[str, Any]
            ],
        ) -> None:
            all_records = (
                accepted_records
                + rejected_records
            )

            if not all_records:
                raise ValueError(
                    "Completed batch must contain "
                    "at least one record"
                )

            last_record_index = max(
                record["record_index"]
                for record in all_records
            )

            source_lines = [
                record["source_line"]
                for record in all_records
                if record.get("source_line")
                is not None
            ]

            last_source_line = (
                max(source_lines)
                if source_lines
                else None
            )

            commit_ingestion_batch(
                database_session=database_session,
                job_id=writer_job_id,
                batch_number=batch_number,
                last_record_index=(
                    last_record_index
                ),
                last_source_line=(
                    last_source_line
                ),
                accepted_records=(
                    accepted_records
                ),
                rejected_records=(
                    rejected_records
                ),
            )

        result = process_file(
            file_location=temporary_path,
            source_format=source_format,
            job_id=job_id,
            validator=validator,
            batch_writer=batch_writer,
            batch_size=1000,
        )

        complete_job(
            database_session=database_session,
            job_id=job_id,
            total_records=(
                result["processed_count"]
            ),
            accepted_count=(
                result["accepted_count"]
            ),
            rejected_count=(
                result["rejected_count"]
            ),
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

    finally:
        if temporary_path is not None:
            temporary_path.unlink(
                missing_ok=True
            )

    return IngestionResponse(
        job_id=job_id,
        filename=filename,
        status="completed",
        total_records=(
            result["processed_count"]
        ),
        accepted_records=(
            result["accepted_count"]
        ),
        rejected_records=(
            result["rejected_count"]
        ),
    )