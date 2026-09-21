import logging
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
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
from app.schemas.validation_config import (
    ValidationConfig,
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
from app.services.provenance_service import (
    attach_file_provenance,
    create_dataset_version,
)
from app.services.record_validator import (
    build_validator,
    validate_record,
)
from app.services.result_storage_service import (
    append_result_batch,
    store_result_streams,
)
from app.services.secure_intake_service import (
    StorageBackend,
    store_secure_raw_upload,
)

logger = logging.getLogger(__name__)

UPLOAD_CHUNK_SIZE = 1024 * 1024
DEFAULT_BATCH_SIZE = 1000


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
        logger.exception(
            "Failed to clean up ingestion metadata"
        )
        database_session.rollback()
        return False


async def _stage_upload(
    file: UploadFile,
    suffix: str,
) -> tuple[Path, int, str]:
    """
    Copy an upload to a temporary file in bounded chunks.

    Return the temporary path, byte size and SHA-256 checksum.
    """

    digest = sha256()
    size_bytes = 0

    # The file is closed by the nested context manager below, while its path
    # remains available for processing after the upload has been staged.
    temporary_file = NamedTemporaryFile(  # noqa: SIM115
        mode="wb",
        suffix=suffix,
        delete=False,
    )

    temporary_path = Path(
        temporary_file.name
    )

    try:
        await file.seek(0)

        with temporary_file:
            while True:
                chunk = await file.read(
                    UPLOAD_CHUNK_SIZE
                )

                if not chunk:
                    break

                digest.update(chunk)
                size_bytes += len(chunk)
                temporary_file.write(chunk)

        return (
            temporary_path,
            size_bytes,
            digest.hexdigest(),
        )

    except Exception:
        temporary_path.unlink(
            missing_ok=True
        )
        raise

    finally:
        await file.seek(0)


def _normalise_validation_error(
    error: Any,
) -> dict[str, Any] | None:
    """
    Convert legacy text errors to the structured
    persistence contract while preserving dictionaries.
    """

    if isinstance(error, dict):
        reason_code = str(
            error.get(
                "reason_code",
                error.get("code", ""),
            )
        ).strip()

        message = str(
            error.get("message", "")
        ).strip()

        if not reason_code or not message:
            return None

        structured_error: dict[str, Any] = {
            "field_path": error.get("field_path"),
            "reason_code": reason_code,
            "message": message,
        }

        if "value_preview" in error:
            structured_error["value_preview"] = (
                error.get("value_preview")
            )

        return structured_error

    message = str(error).strip()

    if not message:
        return None

    return {
        "field_path": None,
        "reason_code": "VALIDATION_ERROR",
        "message": message,
    }


def _validate_payload(
    payload: dict[str, Any],
    validation_config: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    """
    Adapt the current validator to Pallavi's
    format-neutral validator callback.
    """

    del validation_config

    validation_view = {
        key: (
            ""
            if value is None
            else str(value)
        )
        for key, value in payload.items()
    }

    validation_result = validate_record(
        validation_view
    )

    structured_errors = []

    for error in validation_result:
        normalised_error = (
            _normalise_validation_error(error)
        )

        if normalised_error is not None:
            structured_errors.append(
                normalised_error
            )

    return structured_errors


def _record_data(
    payload: Any,
) -> dict[str, Any]:
    """
    Return JSON-object record data for persistence.

    Invalid non-object records are represented safely
    while their reason remains in validation_errors.
    """

    if isinstance(payload, dict):
        return dict(payload)

    if payload is None:
        return {}

    return {
        "value": payload
    }


def _persist_processor_batch(
    database_session: Session,
    job_id: str,
    batch_number: int,
    accepted_batch: list[dict[str, Any]],
    rejected_batch: list[dict[str, Any]],
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    """
    Adapt one processor batch to Mayur's atomic
    persistence contract.
    """

    all_records = (
        accepted_batch + rejected_batch
    )

    if not all_records:
        return [], []

    last_record_index = max(
        int(record["record_index"])
        for record in all_records
    )

    source_lines = [
        int(record["source_line"])
        for record in all_records
        if record.get("source_line") is not None
    ]

    last_source_line = (
        max(source_lines)
        if source_lines
        else None
    )

    accepted_records = [
        {
            "record_index": record["record_index"],
            "source_line": record.get(
                "source_line"
            ),
            "record_data": _record_data(
                record.get(
                    "record_data",
                    record.get("payload"),
                )
            ),
        }
        for record in accepted_batch
    ]

    rejected_records = []

    for record in rejected_batch:
        errors = []

        for error in record.get("errors", []):
            normalised_error = (
                _normalise_validation_error(error)
            )

            if normalised_error is not None:
                errors.append(
                    normalised_error
                )

        if not errors:
            errors = [
                {
                    "field_path": None,
                    "reason_code": "VALIDATION_ERROR",
                    "message": (
                        "Record failed validation"
                    ),
                }
            ]

        rejected_records.append(
            {
                "record_index": (
                    record["record_index"]
                ),
                "source_line": record.get(
                    "source_line"
                ),
                "record_data": _record_data(
                    record.get(
                        "record_data",
                        record.get("payload"),
                    )
                ),
                "errors": errors,
            }
        )

    commit_ingestion_batch(
        database_session=database_session,
        job_id=job_id,
        batch_number=batch_number,
        last_record_index=last_record_index,
        last_source_line=last_source_line,
        accepted_records=accepted_records,
        rejected_records=rejected_records,
    )
    return (
        accepted_records,
        rejected_records,
    )


async def process_upload(
    file: UploadFile,
    database_session: Session,
    upload_metadata: dict[str, Any] | None = None,
    storage_service: StorageBackend | None = None,
    validation_config: ValidationConfig | None = None,
) -> IngestionResponse:
    job_id = str(uuid4())

    raw_filename = (
        file.filename or "uploaded.csv"
    )

    filename = Path(
        raw_filename.replace("\\", "/")
    ).name

    source_format = ""

    if upload_metadata is not None:
        source_format = str(
            upload_metadata.get(
                "source_format"
            )
            or ""
        ).lower()

    if not source_format:
        extension = Path(
            filename
        ).suffix.lower()

        source_format = {
            ".csv": "csv",
            ".json": "json",
            ".ndjson": "ndjson",
        }.get(extension, "")

    if source_format not in {
        "csv",
        "json",
        "ndjson",
    }:
        raise ValueError(
            "Unsupported ingestion source format."
        )
    effective_validation_config = (
        validation_config
        or default_scientific_validation_config()
    )

    staged_path, file_size, calculated_checksum = (
        await _stage_upload(
            file=file,
            suffix=Path(filename).suffix,
        )
    )

    accepted_result_output = None
    rejected_result_output = None

    stored_result_keys: list[str] = []

    try:
        checksum_sha256 = calculated_checksum

        if upload_metadata is not None:
            supplied_checksum = str(
                upload_metadata.get("sha256")
                or calculated_checksum
            ).lower()

            if supplied_checksum != calculated_checksum:
                raise RuntimeError(
                    "Validated upload checksum does not "
                    "match the staged upload checksum."
                )

            checksum_sha256 = supplied_checksum

            supplied_size = upload_metadata.get(
                "size_bytes"
            )

            if (
                supplied_size is not None
                and int(supplied_size) != file_size
            ):
                raise RuntimeError(
                    "Validated upload size does not "
                    "match the staged upload size."
                )

        dataset_name = (
            Path(filename).stem.strip()
            or "Uploaded Dataset"
        )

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

            if existing_job is not None:
                return IngestionResponse(
                    job_id=str(
                        existing_job.job_id
                    ),
                    filename=filename,
                    status=existing_job.status,
                    total_records=(
                        existing_job.total_records or 0
                    ),
                    accepted_records=(
                        existing_job.accepted_records
                        or 0
                    ),
                    rejected_records=(
                        existing_job.rejected_records
                        or 0
                    ),
                )

        stored_filename = (
            f"{job_id}_{filename}"
        )

        if storage_service is not None:
            storage_metadata = (
                await store_secure_raw_upload(
                    file=file,
                    storage_service=storage_service,
                )
            )

            stored_checksum = str(
                storage_metadata["sha256"]
            ).lower()

            if stored_checksum != checksum_sha256:
                raise RuntimeError(
                    "Stored object checksum does not "
                    "match validated upload checksum."
                )

            stored_filename = str(
                storage_metadata["storage_key"]
            )

        elif upload_metadata is not None:
            stored_filename = str(
                upload_metadata.get(
                    "safe_filename"
                )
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
                    database_session=(
                        database_session
                    ),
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

            file_asset = attach_file_provenance(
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
                status="received",
                validation_config=(
                    effective_validation_config.model_dump(
                        mode="json"
                    )
                ),
            )

        except Exception:
            metadata_cleaned = (
                _cleanup_created_metadata(
                    database_session=(
                        database_session
                    ),
                    dataset_id=dataset_id,
                    dataset_created=(
                        dataset_created
                    ),
                    dataset_version_id=(
                        dataset_version_id
                    ),
                    dataset_version_created=(
                        dataset_version_created
                    ),
                    file_asset_id=file_asset_id,
                )
            )

            if (
                metadata_cleaned
                and storage_service is not None
                and stored_filename.startswith(
                    "raw/"
                )
            ):
                try:
                    storage_service.delete_object(
                        stored_filename
                    )
                except Exception:
                    # Preserve the original database failure.
                    logger.exception(
                        "Failed to remove raw upload after database failure"
                    )

            raise

        try:
            start_job(
                database_session=database_session,
                job_id=job_id,
            )

            if storage_service is not None:
                accepted_result_output = (
                    # These streams intentionally remain open across batch
                    # processing and are closed in the outer finally block.
                    NamedTemporaryFile(  # noqa: SIM115
                        mode="w+b",
                        suffix=".ndjson",
                    )
                )

                rejected_result_output = (
                    NamedTemporaryFile(  # noqa: SIM115
                        mode="w+b",
                        suffix=".ndjson",
                    )
                )

            def batch_writer(
                callback_job_id: str,
                batch_number: int,
                accepted_batch: list[
                    dict[str, Any]
                ],
                rejected_batch: list[
                    dict[str, Any]
                ],
            ) -> None:
                (
                    accepted_records,
                    rejected_records,
                ) = _persist_processor_batch(
                    database_session=(
                        database_session
                    ),
                    job_id=callback_job_id,
                    batch_number=batch_number,
                    accepted_batch=accepted_batch,
                    rejected_batch=rejected_batch,
                )

                if (
                    accepted_result_output
                    is not None
                    and rejected_result_output
                    is not None
                ):
                    append_result_batch(
                        accepted_output=(
                            accepted_result_output
                        ),
                        rejected_output=(
                            rejected_result_output
                        ),
                        accepted_records=(
                            accepted_records
                        ),
                        rejected_records=(
                            rejected_records
                        ),
                    )

            validator = build_validator(
                effective_validation_config
            )

            result = process_file(
                file_location=staged_path,
                source_format=source_format,
                job_id=job_id,
                validation_config=(
                    effective_validation_config.model_dump(
                        mode="json"
                    )
                ),
                validator=validator,
                batch_writer=batch_writer,
                batch_size=DEFAULT_BATCH_SIZE,
            )

            accepted_output_location = None
            rejected_output_location = None

            if storage_service is not None:
                if (
                    accepted_result_output is None
                    or rejected_result_output is None
                ):
                    raise RuntimeError(
                        "Result streams were not created."
                    )

                result_locations = (
                    store_result_streams(
                        storage_service=(
                            storage_service
                        ),
                        job_id=job_id,
                        accepted_output=(
                            accepted_result_output
                        ),
                        rejected_output=(
                            rejected_result_output
                        ),
                    )
                )

                accepted_output_location = (
                    result_locations[
                        "accepted_output_location"
                    ]
                )

                rejected_output_location = (
                    result_locations[
                        "rejected_output_location"
                    ]
                )

                stored_result_keys.extend(
                    [
                        accepted_output_location,
                        rejected_output_location,
                    ]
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
                accepted_output_location=(
                    accepted_output_location
                ),
                rejected_output_location=(
                    rejected_output_location
                ),
            )

        except Exception as error:
            if storage_service is not None:
                for result_key in reversed(
                    stored_result_keys
                ):
                    try:
                        storage_service.delete_object(
                            result_key
                        )
                    except Exception:
                        # Preserve the original processing failure.
                        logger.exception(
                            "Failed to remove result object during cleanup"
                        )

            error_message = (
                str(error).strip()
                or error.__class__.__name__
            )

            try:
                fail_job(
                    database_session=(
                        database_session
                    ),
                    job_id=job_id,
                    error_message=error_message,
                )
            except Exception:
                # Preserve the original processing failure.
                logger.exception(
                    "Failed to record ingestion job failure"
                )

            raise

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

    finally:
        if accepted_result_output is not None:
            accepted_result_output.close()

        if rejected_result_output is not None:
            rejected_result_output.close()

        staged_path.unlink(
            missing_ok=True
        )

        await file.seek(0)
