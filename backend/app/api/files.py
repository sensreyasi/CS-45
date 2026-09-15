import os

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    UploadFile,
)
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.ingestion import IngestionResponse
from app.services.csv_parser import CSVParseError
from app.services.file_security import (
    FileSecurityError,
    validate_uploaded_file,
)
from app.services.ingestion_service import process_upload

from app.services.record_validator import (
    CSVValidationError,
)
from app.services.s3_storage_service import (
    S3StorageService,
)
from app.services.secure_intake_service import (
    StorageBackend,
)
from app.services.storage_service import StorageError
from app.services.file_processor import (
    UnsupportedFileFormatError,
)
from app.services.json_reader import (
    JSONParseError,
    JSONStructureError,
)
from app.services.ndjson_reader import (
    NDJSONParseError,
)


router = APIRouter(
    prefix="/api/files",
    tags=["files"],
)


def get_storage_service() -> StorageBackend | None:
    """
    Return real S3/MinIO storage only when explicitly
    enabled.

    Unit/E2E tests therefore do not require MinIO
    unless they intentionally inject a storage backend.
    """

    enabled = os.getenv(
        "OBJECT_STORAGE_ENABLED",
        "false",
    ).strip().lower()

    if enabled not in {
        "1",
        "true",
        "yes",
        "on",
    }:
        return None

    try:
        return S3StorageService.from_environment()
    except StorageError as error:
        raise HTTPException(
            status_code=503,
            detail=str(error),
        ) from error


@router.post(
    "/upload",
    response_model=IngestionResponse,
    summary="Upload and ingest scientific data",
    description=(
        "Validates a CSV, JSON or NDJSON upload, "
        "optionally stores the raw source in object "
        "storage, validates its records, persists "
        "the ingestion result in PostgreSQL, and "
        "returns the completed ingestion summary."
    ),
    responses={
        400: {
            "description": (
                "Invalid filename, content, "
                "or document structure"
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
        503: {
            "description": (
                "Object storage is unavailable"
            )
        },
    },
)
async def upload_file(
    file: UploadFile = File(...),
    database_session: Session = Depends(get_db),
    storage_service: StorageBackend | None = Depends(
        get_storage_service
    ),
):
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

            # Preserve the existing API contract used
            # by Sreya's backend tests.
            detail = "Only CSV files are allowed"

        elif error_message.startswith("UPLOAD-003"):
            status_code = 415
            detail = error_message

        elif error_message.startswith("UPLOAD-005"):
            status_code = 413
            detail = error_message

        else:
            status_code = 400
            detail = error_message

        raise HTTPException(
            status_code=status_code,
            detail=detail,
        ) from error

    try:
        return await process_upload(
            file=file,
            database_session=database_session,
            upload_metadata=upload_metadata,
            storage_service=storage_service,
        )

    except StorageError as error:
        raise HTTPException(
            status_code=503,
            detail=str(error),
        ) from error

    except (
        CSVParseError,
        CSVValidationError,
        JSONParseError,
        JSONStructureError,
        NDJSONParseError,
        UnsupportedFileFormatError,
    ) as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error
