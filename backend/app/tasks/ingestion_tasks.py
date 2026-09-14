import os
import tempfile
from pathlib import Path
from typing import Any

from app.celery_app import celery_app
from app.database.connection import SessionLocal
from app.services.batch_persistence_service import (
    commit_ingestion_batch,
)
from app.services.checkpoint_service import (
    get_latest_checkpoint,
    update_job_status,
)
from app.services.database_service import (
    get_ingestion_job,
)
from app.services.file_processor import process_file


SUPPORTED_FORMATS = {
    ".csv": "csv",
    ".json": "json",
    ".ndjson": "ndjson",
}


def _detect_source_format(
    original_filename: str,
) -> str:
    extension = Path(
        original_filename
    ).suffix.lower()

    source_format = SUPPORTED_FORMATS.get(
        extension
    )

    if source_format is None:
        raise ValueError(
            "Unsupported ingestion source format"
        )

    return source_format


def _resolve_local_file_path(
    storage_reference: str,
) -> Path:
    default_directory = (
        Path(tempfile.gettempdir())
        / "genengine-uploads"
    )

    storage_directory = Path(
        os.getenv(
            "LOCAL_STORAGE_DIRECTORY",
            str(default_directory),
        )
    ).resolve()

    file_path = (
        storage_directory
        / storage_reference
    ).resolve()

    try:
        file_path.relative_to(
            storage_directory
        )
    except ValueError as error:
        raise ValueError(
            "Unsafe storage reference"
        ) from error

    return file_path


def _normalise_record_data(
    payload: Any,
) -> dict[str, Any]:
    if isinstance(payload, dict):
        return payload

    return {
        "value": payload,
    }


def _normalise_errors(
    errors: list[Any],
) -> list[dict[str, Any]]:
    normalised_errors: list[
        dict[str, Any]
    ] = []

    for error in errors:
        if isinstance(error, dict):
            reason_code = str(
                error.get(
                    "reason_code",
                    error.get(
                        "code",
                        "VALIDATION_ERROR",
                    ),
                )
                or "VALIDATION_ERROR"
            ).strip()

            message = str(
                error.get(
                    "message",
                    "Record validation failed",
                )
                or "Record validation failed"
            ).strip()

            normalised_errors.append(
                {
                    "field_path": error.get(
                        "field_path"
                    ),
                    "reason_code": (
                        reason_code
                        or "VALIDATION_ERROR"
                    ),
                    "message": (
                        message
                        or "Record validation failed"
                    ),
                    "value_preview": error.get(
                        "value_preview"
                    ),
                }
            )

            continue

        message = str(error).strip()

        normalised_errors.append(
            {
                "field_path": None,
                "reason_code": (
                    "VALIDATION_ERROR"
                ),
                "message": (
                    message
                    or "Record validation failed"
                ),
                "value_preview": None,
            }
        )

    return normalised_errors


def _create_batch_writer(
    database_session,
):
    def _write_batch(
        job_id: str,
        batch_number: int,
        accepted_batch: list[
            dict[str, Any]
        ],
        rejected_batch: list[
            dict[str, Any]
        ],
    ) -> None:
        accepted_records = [
            {
                "record_index": item[
                    "record_index"
                ],
                "source_line": item.get(
                    "source_line"
                ),
                "record_data": (
                    _normalise_record_data(
                        item.get("payload")
                    )
                ),
            }
            for item in accepted_batch
        ]

        rejected_records = [
            {
                "record_index": item[
                    "record_index"
                ],
                "source_line": item.get(
                    "source_line"
                ),
                "record_data": (
                    _normalise_record_data(
                        item.get("payload")
                    )
                ),
                "errors": (
                    _normalise_errors(
                        list(
                            item.get(
                                "errors"
                            )
                            or []
                        )
                    )
                ),
            }
            for item in rejected_batch
        ]

        all_records = (
            accepted_records
            + rejected_records
        )

        if not all_records:
            raise ValueError(
                "Cannot commit an empty batch"
            )

        last_record_index = max(
            record["record_index"]
            for record in all_records
        )

        source_lines = [
            record["source_line"]
            for record in all_records
            if record["source_line"]
            is not None
        ]

        last_source_line = (
            max(source_lines)
            if source_lines
            else None
        )

        commit_ingestion_batch(
            database_session=(
                database_session
            ),
            job_id=job_id,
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

    return _write_batch


@celery_app.task(
    name="process_ingestion_job"
)
def process_ingestion_job(
    job_id: str,
):
    database_session = SessionLocal()
    job = None

    try:
        job = get_ingestion_job(
            database_session=(
                database_session
            ),
            job_id=job_id,
        )

        if job is None:
            return {
                "job_id": job_id,
                "status": "failed",
                "message": (
                    "Ingestion job not found"
                ),
            }

        if job.status in {
            "completed",
            "completed_with_errors",
        }:
            return {
                "job_id": str(
                    job.job_id
                ),
                "status": job.status,
                "processed_records": (
                    job.processed_records
                    or 0
                ),
                "accepted_records": (
                    job.accepted_records
                    or 0
                ),
                "rejected_records": (
                    job.rejected_records
                    or 0
                ),
                "error_count": (
                    job.error_count
                    or 0
                ),
            }

        if job.status == "failed":
            return {
                "job_id": str(
                    job.job_id
                ),
                "status": "failed",
                "message": (
                    "Ingestion job must be "
                    "retried before processing"
                ),
            }

        file_asset = job.file_asset

        if file_asset is None:
            raise ValueError(
                "Ingestion source file "
                "is unavailable"
            )

        source_format = (
            _detect_source_format(
                file_asset.original_filename
            )
        )

        file_location = (
            _resolve_local_file_path(
                file_asset.stored_filename
            )
        )

        checkpoint = (
            get_latest_checkpoint(
                database_session=(
                    database_session
                ),
                job_id=job_id,
            )
        )

        start_batch = (
            checkpoint.batch_number + 1
            if checkpoint is not None
            else 1
        )

        update_job_status(
            database_session=(
                database_session
            ),
            job_id=job_id,
            status="processing",
        )

        process_file(
            file_location=file_location,
            source_format=source_format,
            job_id=job_id,
            validation_config=(
                job.validation_config
                or None
            ),
            validator=None,
            batch_writer=(
                _create_batch_writer(
                    database_session
                )
            ),
            checkpoint_callback=None,
            batch_size=1000,
            start_batch=start_batch,
        )

        job = get_ingestion_job(
            database_session=(
                database_session
            ),
            job_id=job_id,
        )

        if job is None:
            raise ValueError(
                "Ingestion job disappeared"
            )

        final_status = (
            "completed_with_errors"
            if (
                job.rejected_records
                or 0
            )
            > 0
            else "completed"
        )

        job = update_job_status(
            database_session=(
                database_session
            ),
            job_id=job_id,
            status=final_status,
        )

        return {
            "job_id": str(
                job.job_id
            ),
            "status": job.status,
            "processed_records": (
                job.processed_records
                or 0
            ),
            "accepted_records": (
                job.accepted_records
                or 0
            ),
            "rejected_records": (
                job.rejected_records
                or 0
            ),
            "error_count": (
                job.error_count
                or 0
            ),
        }

    except Exception:
        database_session.rollback()

        if job is not None:
            try:
                update_job_status(
                    database_session=(
                        database_session
                    ),
                    job_id=job_id,
                    status="failed",
                    error_message=(
                        "Worker processing failed"
                    ),
                )
            except Exception:
                database_session.rollback()

        return {
            "job_id": job_id,
            "status": "failed",
            "message": (
                "Worker processing failed"
            ),
        }

    finally:
        database_session.close()