# FastAPI intentionally uses dependency calls in parameter defaults.
# ruff: noqa: B008

import json
import logging
import os
import tempfile
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Response,
    UploadFile,
)
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.authorization_contract import Principal
from app.auth.security import get_current_principal, require_principal_role
from app.database.connection import get_db
from app.models.database_models import (
    IngestionJob,
    IngestionSubmission,
    IngestionSubmissionFile,
    SchemaConfigurationVersion,
    TargetProfileVersionModel,
)
from app.schemas.async_ingestion import (
    QueuedIngestionResponse,
)
from app.schemas.validation_config import (
    ValidationConfig,
)
from app.services.async_upload_service import (
    IngestionQueueError,
    UploadLockUnavailableError,
    create_and_queue_ingestion_scoped,
)
from app.services.dataset_permission_service import (
    SqlAlchemyDatasetScopeReader,
)
from app.services.file_security import (
    MAX_FILE_SIZE,
    FileSecurityError,
    validate_uploaded_file,
)
from app.services.gene_annotation_processor import MAX_ANNOTATION_DOCUMENT_BYTES
from app.services.google_drive_import_service import (
    GoogleDriveImportError,
    retrieve_store_and_queue_drive_file,
)
from app.services.google_oauth_service import (
    GoogleOAuthConfigurationError,
    GoogleOAuthError,
    GoogleReconnectRequired,
    refresh_google_access_token,
)
from app.services.huge_ndjson_mapper import HUGE_FIELD_MAPS
from app.services.ingestion_submission_file_service import (
    mark_submission_file_failure,
)
from app.services.meta_analysis_mapper import META_KINDS
from app.services.s3_storage_service import (
    S3StorageService,
)
from app.services.safe_messages import sanitise_rejection_message
from app.services.schema_configuration_contract import (
    SchemaConfigurationInactiveError,
    SchemaConfigurationNotFoundError,
)
from app.services.secure_intake_service import (
    StorageBackend,
    store_secure_raw_upload,
)
from app.services.storage_service import (
    LocalStorageService,
    StorageError,
)
from app.services.target_profile_api_reader import TargetProfileApiReader
from app.services.target_profile_contract import (
    TargetProfileInactiveError,
    TargetProfileNotFoundError,
    TargetProfileReader,
)
from app.services.target_profile_repository import TargetProfileRepository

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/files",
    tags=["files"],
)


def get_target_profile_upload_reader(
    session: Session = Depends(get_db),
    principal: Principal = Depends(get_current_principal),
) -> TargetProfileReader:
    """Resolve upload selections using the verified principal."""
    return TargetProfileApiReader(session, principal)


def get_storage_service() -> StorageBackend:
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
        try:
            return S3StorageService.from_environment()

        except StorageError as error:
            raise HTTPException(
                status_code=503,
                detail=(
                    "Upload storage is unavailable"
                ),
            ) from error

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


@router.post(
    "/upload",
    response_model=QueuedIngestionResponse,
    status_code=202,
    summary="Upload and queue scientific data",
    description=(
        "Validates and stores a CSV, TSV, JSON or NDJSON "
        "upload, creates an ingestion job and queues "
        "asynchronous processing."
    ),
    responses={
        200: {
            "description": (
                "An identical ingestion already exists"
            )
        },
        400: {
            "description": (
                "Invalid filename, content or "
                "document structure"
            )
        },
        413: {
            "description": (
                "Uploaded file exceeds the "
                "configured size limit"
            )
        },
        415: {
            "description": (
                "Unsupported upload content type"
            )
        },
        404: {
            "description": (
                "Selected schema configuration or target profile "
                "is unavailable"
            )
        },
        409: {
            "description": (
                "Selected schema configuration or target profile "
                "is inactive"
            )
        },
        422: {
            "description": (
                "Invalid validation configuration"
            )
        },
        503: {
            "description": (
                "Storage, target-profile persistence, "
                "or ingestion queue is unavailable"
            )
        },
    },
)
async def upload_file(
    response: Response,
    file: UploadFile = File(...),
    validation_config: str | None = Form(
        default=None
    ),
    schema_configuration_version_id: UUID | None = Form(
        default=None
    ),
    target_profile_version_id: UUID | None = Form(
        default=None
    ),
    database_session: Session = Depends(get_db),
    principal: Principal = Depends(
        require_principal_role("ADMIN")
    ),
    storage_service: StorageBackend = Depends(
        get_storage_service
    ),
    target_profile_reader: TargetProfileReader | None = Depends(
        get_target_profile_upload_reader
    ),
):
    queue_result = await _validate_store_and_queue_upload(
        file=file,
        validation_config=validation_config,
        schema_configuration_version_id=schema_configuration_version_id,
        target_profile_version_id=target_profile_version_id,
        database_session=database_session,
        principal=principal,
        storage_service=storage_service,
        target_profile_reader=target_profile_reader,
    )

    if queue_result.duplicate:
        response.status_code = 200

        return QueuedIngestionResponse(
            job_id=queue_result.job_id,
            status=queue_result.status,
            message=(
                "Identical ingestion "
                "already exists"
            ),
        )

    return QueuedIngestionResponse(
        job_id=queue_result.job_id,
        status="queued",
        message="Ingestion queued",
    )


async def _validate_store_and_queue_upload(
    *,
    file: UploadFile,
    validation_config: str | None,
    schema_configuration_version_id: UUID | None,
    target_profile_version_id: UUID | None,
    database_session: Session,
    principal: Principal,
    storage_service: StorageBackend,
    target_profile_reader: TargetProfileReader | None,
    submission_file: IngestionSubmissionFile | None = None,
):
    parsed_validation_config = None

    if target_profile_version_id is not None:
        if target_profile_reader is None:
            raise HTTPException(
                status_code=503,
                detail=(
                    "Target profile persistence is unavailable"
                ),
            )

        try:
            target_profile_reader.resolve_active_version_for_upload(
                principal.sub,
                target_profile_version_id,
            )
        except TargetProfileNotFoundError as error:
            raise HTTPException(
                status_code=404,
                detail="Target profile not found",
            ) from error
        except TargetProfileInactiveError as error:
            raise HTTPException(
                status_code=409,
                detail="Target profile is inactive",
            ) from error

        if schema_configuration_version_id is None:
            raise HTTPException(
                status_code=422,
                detail="Typed ingestion requires a schema configuration version",
            )

        version = TargetProfileRepository(
            database_session
        ).get_version(target_profile_version_id)
        if version is None:
            raise HTTPException(
                status_code=404,
                detail="Target profile not found",
            )

        extension = Path(file.filename or "").suffix.lower()
        if version.target_kind in {
            "cluster_variant_trait", "gene_summary", "cluster_trait"
        }:
            expected_format = "CSV"
            if version.source_format.upper() != "CSV" or extension != ".csv":
                raise HTTPException(
                    status_code=422,
                    detail="This target profile requires a CSV file",
                )
            if version.target_kind == "cluster_variant_trait":
                context = version.extraction_config
                gene = context.get("gene_symbol")
                chromosome = context.get("chromosome")
                if (
                    not isinstance(gene, str)
                    or not gene.strip()
                    or (
                        chromosome is not None
                        and not isinstance(chromosome, str)
                    )
                ):
                    raise HTTPException(
                        status_code=422,
                        detail="Target profile requires valid gene and chromosome context",
                    )
        elif version.target_kind == "gene_annotations":
            expected_format = "JSON"
            if version.source_format.upper() != "JSON" or extension != ".json":
                raise HTTPException(
                    status_code=422,
                    detail="This target profile requires a gene annotation JSON document",
                )
        elif version.target_kind == "gwas_summary":
            expected_format = "TSV"
            if version.source_format.upper() != "TSV" or extension != ".tsv":
                raise HTTPException(
                    status_code=422,
                    detail="This target profile requires a TSV file",
                )
        elif version.target_kind in {*HUGE_FIELD_MAPS, *META_KINDS, "burden_binning"} or version.target_kind == "wes":
            if version.target_kind in META_KINDS:
                context = version.extraction_config
                if not isinstance(context, dict) or any(
                    not isinstance(context.get(field), str)
                    or not context[field].strip()
                    for field in ("ancestry", "meta_type_context")
                ):
                    raise HTTPException(
                        status_code=422,
                        detail="Meta-analysis profile requires explicit ancestry and meta-type context",
                    )
            expected_format = "NDJSON"
            if (
                version.source_format.upper() != "NDJSON"
                or extension not in {".json", ".ndjson"}
            ):
                raise HTTPException(
                    status_code=422,
                    detail="This target profile requires one JSON object per line",
                )
        else:
            raise HTTPException(
                status_code=422,
                detail="This target profile is not supported by the typed worker",
            )

        source_schema = database_session.get(
            SchemaConfigurationVersion,
            str(schema_configuration_version_id),
        )
        if source_schema is None:
            raise HTTPException(
                status_code=404,
                detail="Schema configuration not found",
            )
        if source_schema.format.upper() != expected_format:
            raise HTTPException(
                status_code=422,
                detail="Source schema format does not match the target profile",
            )

    if (
        validation_config is not None
        and validation_config.strip()
    ):
        try:
            parsed_validation_config = (
                ValidationConfig.model_validate_json(
                    validation_config
                )
            )

        except ValidationError as error:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Invalid validation configuration"
                ),
            ) from error

    try:
        upload_metadata = await validate_uploaded_file(
            file
        )

    except FileSecurityError as error:
        error_message = str(error)

        if error_message.startswith("UPLOAD-001"):
            status_code = 400
            detail = "No file provided"

        elif error_message.startswith("UPLOAD-002"):
            status_code = 400
            detail = (
                "Only CSV, TSV, JSON, and NDJSON "
                "files are allowed"
            )

        elif error_message.startswith("UPLOAD-003"):
            status_code = 415
            detail = sanitise_rejection_message(error_message)
        elif error_message.startswith("UPLOAD-005"):
            status_code = 413
            detail = sanitise_rejection_message(error_message)
        else:
            status_code = 400
            detail = sanitise_rejection_message(error_message)
        raise HTTPException(
            status_code=status_code,
            detail=detail,
        ) from error

    if (
        target_profile_version_id is not None
        and version.target_kind == "gene_annotations"
        and upload_metadata["size_bytes"] > MAX_ANNOTATION_DOCUMENT_BYTES
    ):
        raise HTTPException(
            status_code=413,
            detail="Gene annotation documents must not exceed 32 MiB",
        )

    try:
        storage_metadata = (
            await store_secure_raw_upload(
                file=file,
                storage_service=storage_service,
            )
        )

        if (
            str(storage_metadata["sha256"]).lower()
            != str(upload_metadata["sha256"]).lower()
            or int(storage_metadata["size_bytes"])
            != int(upload_metadata["size_bytes"])
        ):
            try:
                storage_service.delete_object(
                    storage_metadata[
                        "storage_reference"
                    ]
                )
            except Exception:
                logger.exception(
                    "Failed to remove an invalid stored upload"
                )

            raise StorageError(
                "Stored upload verification failed"
            )

    except StorageError as error:
        raise HTTPException(
            status_code=503,
            detail="Upload storage is unavailable",
        ) from error

    try:
        scope_reader = SqlAlchemyDatasetScopeReader(
            database_session
        )

        queue_result = await create_and_queue_ingestion_scoped(
            database_session=database_session,
            original_filename=(
                storage_metadata[
                    "original_filename"
                ]
            ),
            stored_filename=(
                storage_metadata[
                    "storage_reference"
                ]
            ),
            file_size=(
                storage_metadata["size_bytes"]
            ),
            checksum_sha256=(
                storage_metadata["sha256"]
            ),
            validation_config=(
                parsed_validation_config.model_dump(
                    mode="json"
                )
                if parsed_validation_config
                is not None
                else None
            ),
            schema_configuration_version_id=(
                schema_configuration_version_id
            ),
            storage_service=storage_service,
            subject=principal.sub,
            scope_reader=scope_reader,
            **(
                {"target_profile_version_id": target_profile_version_id}
                if target_profile_version_id is not None
                else {}
            ),
            **(
                {"submission_file": submission_file}
                if submission_file is not None
                else {}
            ),
        )

    except UploadLockUnavailableError as error:
        raise HTTPException(
            status_code=503,
            detail="Upload is temporarily unavailable",
        ) from error

    except IngestionQueueError as error:
        raise HTTPException(
            status_code=503,
            detail="Ingestion queue is unavailable",
        ) from error

    except StorageError as error:
        raise HTTPException(
            status_code=503,
            detail="Upload storage is unavailable",
        ) from error

    except TargetProfileInactiveError as error:
        raise HTTPException(
            status_code=409,
            detail="Target profile is inactive",
        ) from error

    except TargetProfileNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail="Target profile not found",
        ) from error

    except SchemaConfigurationInactiveError as error:
        raise HTTPException(
            status_code=409,
            detail="Schema configuration is inactive",
        ) from error

    except SchemaConfigurationNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail="Schema configuration not found",
        ) from error

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail="Ingestion setup failed",
        ) from error

    return queue_result


@router.post("/submissions", status_code=202)
async def submit_local_files(
    files: list[UploadFile] = File(...),
    file_options: str = Form(...),
    database_session: Session = Depends(get_db),
    principal: Principal = Depends(require_principal_role("ADMIN")),
    storage_service: StorageBackend = Depends(get_storage_service),
    target_profile_reader: TargetProfileReader | None = Depends(
        get_target_profile_upload_reader
    ),
):
    try:
        options = json.loads(file_options)
        if not isinstance(options, list) or not files or len(options) != len(files):
            raise ValueError("Expected one options object per file")
        if any(not isinstance(option, dict) for option in options):
            raise ValueError("File options must be objects")

        selections = [
            (
                UUID(str(option["schema_configuration_version_id"])),
                UUID(str(option["target_profile_version_id"])),
            )
            for option in options
        ]
    except (KeyError, TypeError, ValueError) as error:
        raise HTTPException(
            status_code=422,
            detail="Provide one schema and target-profile version per file",
        ) from error

    for schema_id, profile_id in selections:
        if (
            database_session.get(SchemaConfigurationVersion, str(schema_id)) is None
            or database_session.get(TargetProfileVersionModel, str(profile_id)) is None
        ):
            raise HTTPException(
                status_code=404,
                detail="A selected configuration version is unavailable",
            )

    parent_id = str(uuid4())
    database_session.add(
        IngestionSubmission(id=parent_id, submitted_by=principal.sub)
    )
    database_session.flush()

    item_ids = [str(uuid4()) for _ in files]
    for file, item_id, (schema_id, profile_id) in zip(
        files, item_ids, selections, strict=True
    ):
        database_session.add(
            IngestionSubmissionFile(
                id=item_id,
                submission_id=parent_id,
                source="local",
                original_filename=Path(
                    (file.filename or "").replace("\\", "/")
                ).name[:255],
                schema_configuration_version_id=str(schema_id),
                target_profile_version_id=str(profile_id),
            )
        )
    database_session.commit()

    results = []
    for file, item_id, (schema_id, profile_id) in zip(
        files, item_ids, selections, strict=True
    ):
        item = database_session.get(IngestionSubmissionFile, item_id)
        error_code = None
        try:
            queued = await _validate_store_and_queue_upload(
                file=file,
                validation_config=None,
                schema_configuration_version_id=schema_id,
                target_profile_version_id=profile_id,
                database_session=database_session,
                principal=principal,
                storage_service=storage_service,
                target_profile_reader=target_profile_reader,
                submission_file=item,
            )
            status = queued.status
            if status == "failed":
                error_code = "QUEUE_SUBMISSION_FAILED"
        except HTTPException as error:
            database_session.rollback()
            error_code = {
                400: "INVALID_FILE",
                404: "CONFIGURATION_UNAVAILABLE",
                409: "CONFIGURATION_INACTIVE",
                413: "FILE_TOO_LARGE",
                415: "UNSUPPORTED_FILE_TYPE",
                422: "INVALID_FILE_CONFIGURATION",
            }.get(error.status_code, "UPLOAD_FAILED")
            item = database_session.get(IngestionSubmissionFile, item_id)
            if item.ingestion_job_id is None:
                item.intake_status = "failed"
                item.error_code = error_code
                database_session.commit()
            status = "failed"

        action = _submission_retry_action(status, item.ingestion_job_id)

        results.append(
            {
                "upload_item_id": item_id,
                "file_id": item.file_asset_id,
                "job_id": item.ingestion_job_id,
                "filename": item.original_filename,
                "source": item.source,
                "status": status,
                "error": {"code": error_code} if error_code else None,
                "action": action,
            }
        )
    return {"parent_job_id": parent_id, "files": results}


class DriveSubmissionFileRequest(BaseModel):
    drive_file_id: str = Field(min_length=1, max_length=255, pattern=r"^[A-Za-z0-9_-]+$")
    filename: str | None = Field(default=None, max_length=255)
    schema_configuration_version_id: UUID
    target_profile_version_id: UUID


class DriveSubmissionRequest(BaseModel):
    files: list[DriveSubmissionFileRequest] = Field(min_length=1)


async def get_drive_submission_access_token(
    database_session: Session = Depends(get_db),
    principal: Principal = Depends(
        require_principal_role("ADMIN")
    ),
) -> str:
    """Resolve Google authorization for the signed-in app user."""
    try:
        return await refresh_google_access_token(
            database_session=database_session,
            subject=principal.sub,
        )
    except GoogleReconnectRequired as error:
        raise HTTPException(
            status_code=401,
            detail={
                "code": "GOOGLE_RECONNECT_REQUIRED",
                "message": (
                    "Connect or reconnect your Google account "
                    "before importing Drive files."
                ),
            },
        ) from error
    except GoogleOAuthConfigurationError as error:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "GOOGLE_AUTH_UNAVAILABLE",
                "message": (
                    "Google authorization is temporarily unavailable."
                ),
            },
        ) from error
    except GoogleOAuthError as error:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "GOOGLE_AUTH_UNAVAILABLE",
                "message": (
                    "Google authorization is temporarily unavailable."
                ),
            },
        ) from error


@router.post("/submissions/drive", status_code=202)
async def submit_drive_files(
    submission: DriveSubmissionRequest,
    database_session: Session = Depends(get_db),
    principal: Principal = Depends(require_principal_role("ADMIN")),
    storage_service: StorageBackend = Depends(get_storage_service),
    target_profile_reader: TargetProfileReader = Depends(
        get_target_profile_upload_reader
    ),
    access_token: str = Depends(get_drive_submission_access_token),
):
    parent_id = str(uuid4())
    database_session.add(IngestionSubmission(id=parent_id, submitted_by=principal.sub))
    database_session.flush()

    item_ids = []
    for selection in submission.files:
        schema_id = str(selection.schema_configuration_version_id)
        profile_id = str(selection.target_profile_version_id)
        schema = database_session.get(SchemaConfigurationVersion, schema_id)
        error_code = None

        if schema is None:
            schema_id = None
            error_code = "CONFIGURATION_UNAVAILABLE"
        elif not schema.is_active or not schema.configuration.is_active:
            error_code = "CONFIGURATION_INACTIVE"

        try:
            target_profile_reader.resolve_active_version_for_upload(
                principal.sub, selection.target_profile_version_id
            )
        except TargetProfileNotFoundError:
            profile_id = None
            error_code = "CONFIGURATION_UNAVAILABLE"
        except TargetProfileInactiveError:
            error_code = error_code or "CONFIGURATION_INACTIVE"

        item_id = str(uuid4())
        item_ids.append(item_id)
        database_session.add(
            IngestionSubmissionFile(
                id=item_id,
                submission_id=parent_id,
                source="google_drive",
                drive_file_id=selection.drive_file_id,
                original_filename=selection.filename,
                schema_configuration_version_id=schema_id,
                target_profile_version_id=profile_id,
                intake_status="failed" if error_code else "pending",
                error_code=error_code,
            )
        )
    database_session.commit()

    results = []
    scope_reader = SqlAlchemyDatasetScopeReader(database_session)
    for item_id in item_ids:
        item = database_session.get(IngestionSubmissionFile, item_id)
        if item.error_code:
            results.append({
                "upload_item_id": item_id,
                "file_id": None,
                "job_id": None,
                "filename": item.original_filename,
                "source": item.source,
                "status": item.intake_status,
                "error": {"code": item.error_code},
                "action": None,
            })
            continue

        error_code = None
        try:
            imported = await retrieve_store_and_queue_drive_file(
                database_session=database_session,
                submission_file_id=item_id,
                principal=principal,
                access_token=access_token,
                storage_service=storage_service,
                scope_reader=scope_reader,
            )
            status = imported["status"]
            filename = imported["original_filename"]
            if status == "failed" and not imported["duplicate"]:
                error_code = "QUEUE_SUBMISSION_FAILED"
        except GoogleDriveImportError as error:
            status = error.intake_status
            error_code = error.error_code
            filename = None
        except FileSecurityError:
            status = "failed"
            error_code = "INVALID_FILE_CONFIGURATION"
            filename = None
            mark_submission_file_failure(
                database_session=database_session,
                submission_file_id=item_id,
                intake_status=status,
                error_code=error_code,
            )

        item = database_session.get(IngestionSubmissionFile, item_id)
        results.append({
            "upload_item_id": item_id,
            "file_id": item.file_asset_id,
            "job_id": item.ingestion_job_id,
            "filename": filename or item.original_filename,
            "source": item.source,
            "status": status,
            "error": {"code": error_code} if error_code else None,
            "action": _submission_retry_action(status, item.ingestion_job_id),
        })

    return {"parent_job_id": parent_id, "files": results}


def _submission_retry_action(
    status: str, job_id: str | None
) -> dict[str, str | bool] | None:
    if status != "failed" or job_id is None:
        return None

    return {
        "type": "retry_processing",
        "label": "Retry processing",
        "enabled": True,
        "method": "POST",
        "endpoint": f"/api/v1/ingestions/{job_id}/retry",
    }


@router.get("/submissions/{parent_job_id}")
def get_local_submission_status(
    parent_job_id: UUID,
    database_session: Session = Depends(get_db),
    principal: Principal = Depends(require_principal_role("ADMIN")),
):
    parent_id = str(parent_job_id)
    submission = database_session.get(IngestionSubmission, parent_id)
    if submission is None or submission.submitted_by != principal.sub:
        raise HTTPException(status_code=404, detail="Submission not found")

    rows = database_session.execute(
        select(IngestionSubmissionFile, IngestionJob)
        .outerjoin(
            IngestionJob,
            IngestionJob.job_id == IngestionSubmissionFile.ingestion_job_id,
        )
        .where(IngestionSubmissionFile.submission_id == parent_id)
        .order_by(IngestionSubmissionFile.id)
    ).all()

    count_fields = (
        "total_records",
        "processed_records",
        "accepted_records",
        "rejected_records",
        "skipped_records",
        "error_count",
    )
    totals = dict.fromkeys(count_fields[1:], 0)
    file_counts = {
        "total": len(rows),
        "completed": 0,
        "failed": 0,
        "pending": 0,
        "processing": 0,
    }
    counted_jobs = set()
    files = []

    for item, job in rows:
        item_status = job.status if job is not None else item.intake_status
        counts = {
            field: getattr(job, field) if job is not None else 0
            for field in count_fields
        }

        if job is not None and job.job_id not in counted_jobs:
            counted_jobs.add(job.job_id)
            for field in totals:
                totals[field] += counts[field]

        if item_status in {"completed", "completed_with_errors"}:
            file_counts["completed"] += 1
        elif item_status in {"failed", "retrieval_failed", "storage_failed"}:
            file_counts["failed"] += 1
        elif item_status in {"received", "queued", "running", "processing"}:
            file_counts["processing"] += 1
        else:
            file_counts["pending"] += 1

        error_code = item.error_code
        if job is not None and job.status == "failed":
            error_code = (
                "QUEUE_SUBMISSION_FAILED"
                if job.error_message == "Queue submission failed"
                else "PROCESSING_FAILED"
            )

        files.append(
            {
                "upload_item_id": item.id,
                "file_id": item.file_asset_id,
                "job_id": item.ingestion_job_id,
                "filename": item.original_filename,
                "source": item.source,
                "schema_configuration_version_id": item.schema_configuration_version_id,
                "target_profile_version_id": item.target_profile_version_id,
                "status": item_status,
                "counts": counts,
                "error": {"code": error_code} if error_code else None,
                "action": _submission_retry_action(
                    item_status, item.ingestion_job_id
                ),
            }
        )

    completed = file_counts["completed"]
    failed = file_counts["failed"]
    if file_counts["processing"] or (
        file_counts["pending"] and (completed or failed)
    ):
        status = "processing"
    elif completed and failed:
        status = "partially_failed"
    elif failed:
        status = "failed"
    elif completed:
        status = "completed"
    else:
        status = "pending"

    return {
        "parent_job_id": parent_id,
        "status": status,
        "file_counts": file_counts,
        "totals": totals,
        "files": files,
    }


@router.get("/upload-limits", summary="Get configured upload size limit")
def get_upload_limits() -> dict[str, int]:
    """Expose the same byte limit enforced during upload validation."""
    return {"max_file_size_bytes": MAX_FILE_SIZE}
