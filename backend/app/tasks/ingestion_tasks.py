import logging
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, BinaryIO
from uuid import UUID

from sqlalchemy import select

from app.celery_app import celery_app
from app.database.connection import SessionLocal
from app.models.database_models import (
    AcceptedRecord,
    RejectedRecord,
)
from app.schemas.validation_config import (
    ValidationConfig,
    default_scientific_validation_config,
)
from app.services.batch_persistence_service import (
    commit_ingestion_batch,
)
from app.services.checkpoint_service import (
    get_latest_checkpoint,
    update_job_status,
)
from app.services.database_service import (
    complete_job,
    get_ingestion_job,
)
from app.services.file_processor import process_file
from app.services.gene_annotation_processor import process_gene_annotations
from app.services.huge_ndjson_mapper import HUGE_FIELD_MAPS
from app.services.job_recovery_lock import try_job_lock
from app.services.meta_analysis_mapper import META_KINDS
from app.services.record_validator import (
    build_validator,
)
from app.services.result_storage_service import (
    append_result_batch,
    store_result_streams,
)
from app.services.runtime_audit_service import (
    INGESTION_COMPLETED,
    INGESTION_FAILED,
    INGESTION_STARTED,
    WORKER_ACTOR,
    emit_ingestion_audit_event,
)
from app.services.s3_storage_service import (
    S3StorageService,
)
from app.services.schema_configuration_repository import (
    SqlAlchemySchemaConfigurationRepository,
)
from app.services.schema_configuration_validator import (
    schema_configuration_to_validation_config,
)
from app.services.scientific_csv_processor import process_raw_results_csv
from app.services.scientific_ndjson_processor import process_scientific_ndjson
from app.services.scientific_result_export import write_typed_accepted_results
from app.services.scientific_tsv_processor import process_scientific_tsv
from app.services.secure_intake_service import (
    StorageBackend,
)
from app.services.storage_service import (
    LocalStorageService,
)
from app.services.target_profile_repository import TargetProfileRepository
from app.services.wes_ndjson_processor import process_wes_ndjson
from app.services.zstd_json_service import (
    decompress_json_zst_to_temporary_file,
)

logger = logging.getLogger(__name__)

SUPPORTED_FORMATS = {
    ".csv": "csv",
    ".tsv": "tsv",
    ".json": "json",
    ".ndjson": "ndjson",
    ".json.zst": "json_zst",
}

BATCH_SIZE = 1000

MAX_DECOMPRESSED_SIZE_MB = int(
    os.getenv(
        "MAX_DECOMPRESSED_SIZE_MB",
        os.getenv(
            "MAX_UPLOAD_SIZE_MB",
            "10",
        ),
    )
)

MAX_DECOMPRESSED_SIZE_BYTES = (
    MAX_DECOMPRESSED_SIZE_MB
    * 1024
    * 1024
)


def _resolve_job_validation_config(
    database_session,
    job,
) -> ValidationConfig:
    """
    Resolve the immutable schema version selected for a job.

    Legacy jobs without a schema version continue using their stored
    validation configuration.
    """

    selected_version_id = getattr(
        job,
        "schema_configuration_version_id",
        None,
    )

    if selected_version_id is None:
        return ValidationConfig.model_validate(
            job.validation_config
            or (
                default_scientific_validation_config()
                .model_dump(mode="json")
            )
        )

    try:
        version_id = UUID(
            str(selected_version_id)
        )
    except (TypeError, ValueError) as error:
        raise ValueError(
            "Ingestion job references an invalid "
            "schema configuration version"
        ) from error

    repository = (
        SqlAlchemySchemaConfigurationRepository(
            database_session
        )
    )
    version = (
        repository.get_configuration_version_for_job(
            version_id
        )
    )

    if version is None:
        raise ValueError(
            "Ingestion job references a missing "
            "schema configuration version"
        )

    return schema_configuration_to_validation_config(
        version,
        require_active=False,
    )


def _detect_source_format(
    original_filename: str,
) -> str:
    lowered = original_filename.lower()

    extension = (
        ".json.zst"
        if lowered.endswith(".json.zst")
        else Path(original_filename).suffix.lower()
    )

    source_format = SUPPORTED_FORMATS.get(
        extension
    )

    if source_format is None:
        raise ValueError(
            "Unsupported ingestion source format"
        )

    return source_format


def _get_storage_service() -> StorageBackend:
    enabled = os.getenv(
        "OBJECT_STORAGE_ENABLED",
        "false",
    ).strip().lower()

    if enabled in {
        "1",
        "true",
        "yes",
        "on",
    }:
        return S3StorageService.from_environment()

    default_directory = (
        Path(tempfile.gettempdir())
        / "genengine-uploads"
    )

    storage_directory = os.getenv(
        "LOCAL_STORAGE_DIRECTORY",
        str(default_directory),
    )

    return LocalStorageService(
        storage_directory
    )


def _download_source_file(
    storage_service: StorageBackend,
    storage_reference: str,
    original_filename: str,
) -> Path:
    suffix = Path(
        original_filename
    ).suffix.lower()

    # The path remains in use after download. The stream itself is closed by
    # the nested context manager below.
    temporary_file = NamedTemporaryFile(  # noqa: SIM115
        mode="w+b",
        suffix=suffix,
        delete=False,
    )

    temporary_path = Path(
        temporary_file.name
    )

    try:
        with temporary_file:
            storage_service.download_to_stream(
                storage_reference,
                temporary_file,
            )

        return temporary_path

    except Exception:
        temporary_path.unlink(
            missing_ok=True
        )
        raise


@contextmanager
def _prepare_processing_source(
    source_path: Path,
    source_format: str,
):
    """
    Prepare the local source used by the format reader.

    Ordinary formats use the downloaded source directly.
    JSON Zstandard sources are decompressed into a bounded
    temporary JSON file and exposed to the existing JSON reader.
    """

    if source_format != "json_zst":
        yield source_path, source_format
        return

    with decompress_json_zst_to_temporary_file(
        source_path,
        max_decompressed_bytes=(
            MAX_DECOMPRESSED_SIZE_BYTES
        ),
    ) as decompressed_path:
        yield decompressed_path, "json"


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
                    "reason_code": reason_code,
                    "message": message,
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
                "reason_code": "VALIDATION_ERROR",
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
                        item.get(
                            "record_data",
                            item.get("payload"),
                        )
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
                        item.get(
                            "record_data",
                            item.get("payload"),
                        )
                    )
                ),
                "errors": (
                    _normalise_errors(
                        list(
                            item.get("errors")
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
            database_session=database_session,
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


def _write_persisted_results(
    database_session,
    job_id: str,
    accepted_output: BinaryIO,
    rejected_output: BinaryIO,
    target_profile_version_id: str | None = None,
) -> None:
    offset = 0

    if target_profile_version_id is not None:
        write_typed_accepted_results(
            database_session, job_id, accepted_output, rejected_output,
            batch_size=BATCH_SIZE,
        )
    else:
        while True:
            rows = database_session.scalars(
                select(AcceptedRecord)
                .where(
                    AcceptedRecord.job_id == job_id
                )
                .order_by(
                    AcceptedRecord.row_number.asc()
                )
                .offset(offset)
                .limit(BATCH_SIZE)
            ).all()

            if not rows:
                break

            accepted_records = [
                {
                    "record_index": row.row_number,
                    "source_line": row.source_line,
                    "record_data": row.record_data,
                }
                for row in rows
            ]

            append_result_batch(
                accepted_output=accepted_output,
                rejected_output=rejected_output,
                accepted_records=accepted_records,
                rejected_records=[],
            )

            offset += len(rows)

    offset = 0

    while True:
        rows = database_session.scalars(
            select(RejectedRecord)
            .where(
                RejectedRecord.job_id == job_id
            )
            .order_by(
                RejectedRecord.row_number.asc()
            )
            .offset(offset)
            .limit(BATCH_SIZE)
        ).all()

        if not rows:
            break

        rejected_records = []

        for row in rows:
            structured_errors = sorted(
                row.validation_errors
                    or [],
                key=lambda error: (
                    error.id or 0
                ),
            )

            errors = [
                {
                    "field_path": (
                        error.field_path
                    ),
                    "reason_code": (
                        error.reason_code
                    ),
                    "message": error.message,
                    "value_preview": (
                        error.value_preview
                    ),
                }
                for error in structured_errors
            ]

            if not errors:
                errors = [
                    {
                        "field_path": None,
                        "reason_code": (
                            "VALIDATION_ERROR"
                        ),
                        "message": (
                            row.error_reason
                            or (
                                "Record validation "
                                "failed"
                            )
                        ),
                        "value_preview": None,
                    }
                ]

            rejected_records.append(
                {
                    "record_index": (
                        row.row_number
                    ),
                    "source_line": (
                        row.source_line
                    ),
                    "record_data": (
                        row.record_data
                    ),
                    "errors": errors,
                }
            )

        append_result_batch(
            accepted_output=accepted_output,
            rejected_output=rejected_output,
            accepted_records=[],
            rejected_records=(
                rejected_records
            ),
        )

        offset += len(rows)


def _run_ingestion_job(
    job_id: str,
):
    database_session = SessionLocal()

    job = None
    storage_service = None
    source_path = None
    accepted_output = None
    rejected_output = None
    stored_result_keys: list[str] = []

    try:
        job = get_ingestion_job(
            database_session=database_session,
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
                "job_id": str(job.job_id),
                "status": job.status,
                "processed_records": (
                    job.processed_records or 0
                ),
                "accepted_records": (
                    job.accepted_records or 0
                ),
                "rejected_records": (
                    job.rejected_records or 0
                ),
                "error_count": (
                    job.error_count or 0
                ),
            }

        if job.status == "failed":
            return {
                "job_id": str(job.job_id),
                "status": "failed",
                "message": (
                    "Ingestion job must be "
                    "retried before processing"
                ),
            }

        file_asset = job.file_asset

        if file_asset is None:
            raise ValueError(
                "Ingestion source file is unavailable"
            )

        source_format = (
            _detect_source_format(
                file_asset.original_filename
            )
        )

        storage_service = (
            _get_storage_service()
        )

        source_path = (
            _download_source_file(
                storage_service=storage_service,
                storage_reference=(
                    file_asset.stored_filename
                ),
                original_filename=(
                    file_asset.original_filename
                ),
            )
        )

        checkpoint = get_latest_checkpoint(
            database_session=database_session,
            job_id=job_id,
        )

        start_batch = (
            checkpoint.batch_number + 1
            if checkpoint is not None
            else 1
        )

        update_job_status(
            database_session=database_session,
            job_id=job_id,
            status="processing",
        )

        emit_ingestion_audit_event(
            database_session=database_session,
            job_id=job_id,
            action=INGESTION_STARTED,
            actor=WORKER_ACTOR,
            event_details={
                "source_format": source_format,
                "start_batch": start_batch,
            },
        )

        if getattr(job, "target_profile_version_id", None) is not None:
            version = TargetProfileRepository(
                database_session
            ).get_job_version(job_id)
            if (
                version.target_kind in {
                    "cluster_variant_trait", "gene_summary", "cluster_trait"
                }
                and source_format == "csv"
            ):
                context = version.extraction_config
                process_raw_results_csv(
                    database_session,
                    job_id=job_id,
                    source_path=source_path,
                    gene_symbol=context.get("gene_symbol"),
                    chromosome=context.get("chromosome"),
                    batch_size=BATCH_SIZE,
                )
            elif (
                version.target_kind == "gene_annotations"
                and source_format == "json"
            ):
                process_gene_annotations(
                    database_session,
                    job_id=job_id,
                    source_path=source_path,
                    batch_size=BATCH_SIZE,
                )
            elif (
                version.target_kind == "gwas_summary"
                and source_format == "tsv"
            ):
                process_scientific_tsv(
                    database_session,
                    job_id=job_id,
                    source_path=source_path,
                    batch_size=BATCH_SIZE,
                )
            elif (
                version.target_kind == "wes"
                and source_format in {"json", "ndjson"}
            ):
                process_wes_ndjson(
                    database_session,
                    job_id=job_id,
                    source_path=source_path,
                    batch_size=BATCH_SIZE,
                )
            elif (
                version.target_kind in {*HUGE_FIELD_MAPS, *META_KINDS, "burden_binning"}
                and source_format in {"json", "ndjson"}
            ):
                process_scientific_ndjson(
                    database_session,
                    job_id=job_id,
                    source_path=source_path,
                    batch_size=BATCH_SIZE,
                )
            else:
                raise ValueError("Unsupported typed ingestion profile")
        else:
            validation_config = (
                _resolve_job_validation_config(
                    database_session=database_session,
                    job=job,
                )
            )

            validator = build_validator(
                validation_config
            )

            with _prepare_processing_source(
                source_path,
                source_format,
            ) as (
                processing_path,
                processing_format,
            ):
                process_file(
                    file_location=processing_path,
                    source_format=processing_format,
                    job_id=job_id,
                    validation_config=(
                        validation_config.model_dump(
                            mode="json"
                        )
                    ),
                    validator=validator,
                    batch_writer=(
                        _create_batch_writer(
                            database_session
                        )
                    ),
                    checkpoint_callback=None,
                    batch_size=BATCH_SIZE,
                    start_batch=start_batch,
                )

        job = get_ingestion_job(
            database_session=database_session,
            job_id=job_id,
        )

        if job is None:
            raise ValueError(
                "Ingestion job disappeared"
            )

        # These streams span result generation and object storage. They are
        # closed in the function's finally block.
        accepted_output = NamedTemporaryFile(  # noqa: SIM115
            mode="w+b",
            suffix=".ndjson",
        )

        rejected_output = NamedTemporaryFile(  # noqa: SIM115
            mode="w+b",
            suffix=".ndjson",
        )

        _write_persisted_results(
            database_session=database_session,
            job_id=job_id,
            accepted_output=accepted_output,
            rejected_output=rejected_output,
            **(
                {"target_profile_version_id": job.target_profile_version_id}
                if getattr(job, "target_profile_version_id", None) is not None
                else {}
            ),
        )

        result_locations = store_result_streams(
            storage_service=storage_service,
            job_id=job_id,
            accepted_output=accepted_output,
            rejected_output=rejected_output,
        )

        accepted_location = result_locations[
            "accepted_output_location"
        ]

        rejected_location = result_locations[
            "rejected_output_location"
        ]

        stored_result_keys.extend(
            [
                accepted_location,
                rejected_location,
            ]
        )

        final_status = (
            "completed_with_errors"
            if (job.rejected_records or 0) > 0
            else "completed"
        )

        job = complete_job(
            database_session=database_session,
            job_id=job_id,
            total_records=(
                job.processed_records or 0
            ),
            accepted_count=(
                job.accepted_records or 0
            ),
            rejected_count=(
                job.rejected_records or 0
            ),
            accepted_output_location=(
                accepted_location
            ),
            rejected_output_location=(
                rejected_location
            ),
            status=final_status,
            **(
                {"skipped_count": job.skipped_records}
                if getattr(job, "target_profile_version_id", None) is not None
                else {}
            ),
        )

        emit_ingestion_audit_event(
            database_session=database_session,
            job_id=job_id,
            action=INGESTION_COMPLETED,
            actor=WORKER_ACTOR,
            event_details={
                "status": job.status,
                "processed_records": (
                    job.processed_records or 0
                ),
                "accepted_records": (
                    job.accepted_records or 0
                ),
                "rejected_records": (
                    job.rejected_records or 0
                ),
                "error_count": (
                    job.error_count or 0
                ),
            },
        )

        return {
            "job_id": str(job.job_id),
            "status": job.status,
            "processed_records": (
                job.processed_records or 0
            ),
            "accepted_records": (
                job.accepted_records or 0
            ),
            "rejected_records": (
                job.rejected_records or 0
            ),
            "error_count": (
                job.error_count or 0
            ),
        }

    except Exception:
        logger.exception(
            "Ingestion worker processing failed"
        )

        database_session.rollback()

        if storage_service is not None:
            for storage_key in reversed(
                stored_result_keys
            ):
                try:
                    storage_service.delete_object(
                        storage_key
                    )
                except Exception:
                    # Cleanup must not hide the original worker failure.
                    logger.exception(
                        "Failed to remove result object "
                        "during worker cleanup"
                    )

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

                emit_ingestion_audit_event(
                    database_session=database_session,
                    job_id=job_id,
                    action=INGESTION_FAILED,
                    actor=WORKER_ACTOR,
                    event_details={
                        "status": "failed",
                        "reason_code": (
                            "WORKER_PROCESSING_FAILED"
                        ),
                    },
                )

            except Exception:
                # Preserve the original worker failure.
                logger.exception(
                    "Failed to record worker job failure"
                )
                database_session.rollback()

        return {
            "job_id": job_id,
            "status": "failed",
            "message": (
                "Worker processing failed"
            ),
        }

    finally:
        if accepted_output is not None:
            accepted_output.close()

        if rejected_output is not None:
            rejected_output.close()

        if source_path is not None:
            source_path.unlink(
                missing_ok=True
            )

        database_session.close()


@celery_app.task(
    name="process_ingestion_job"
)
def process_ingestion_job(job_id: str):
    """Execute only while holding the crash-released per-job database lock."""
    with try_job_lock(job_id) as acquired:
        if not acquired:
            # Another worker or recovery request already owns this job.
            # Do not modify its status or replay a committed batch.
            return {
                "job_id": job_id,
                "status": "processing",
                "message": "Ingestion job already processing",
            }

        return _run_ingestion_job(job_id)
