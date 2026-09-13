import os
import tempfile
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    UploadFile,
)
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.async_ingestion import QueuedIngestionResponse
from app.services.async_upload_service import (
    create_and_queue_ingestion,
)
from app.services.file_security import (
    FileSecurityError,
    validate_uploaded_file,
)
from app.services.secure_intake_service import (
    StorageBackend,
    store_secure_raw_upload,
)
from app.services.storage_service import (
    LocalStorageService,
    StorageError,
)


router = APIRouter(
    prefix="/api/files",
    tags=["files"],
)


def get_storage_service() -> StorageBackend:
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
    summary="Upload and queue a file for ingestion",
    description=(
        "Validates and stores a local CSV, JSON, "
        "or NDJSON upload, creates an ingestion job, "
        "and queues asynchronous processing."
    ),
    responses={
        400: {
            "description": (
                "Invalid filename, file content, "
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
                "Storage or ingestion queue "
                "is unavailable"
            )
        },
    },
)
async def upload_file(
    file: UploadFile = File(...),
    database_session: Session = Depends(get_db),
    storage_service: StorageBackend = Depends(
        get_storage_service
    ),
):
    try:
        await validate_uploaded_file(file)

    except FileSecurityError as error:
        error_message = str(error)

        if error_message.startswith("UPLOAD-001"):
            status_code = 400
            detail = "No file provided"

        elif error_message.startswith("UPLOAD-002"):
            status_code = 400
            detail = (
                "Only CSV, JSON, and NDJSON "
                "files are allowed"
            )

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
        storage_metadata = (
            await store_secure_raw_upload(
                file=file,
                storage_service=storage_service,
            )
        )

    except StorageError as error:
        raise HTTPException(
            status_code=503,
            detail="Upload storage is unavailable",
        ) from error

    except Exception as error:
        raise HTTPException(
            status_code=503,
            detail="Upload storage is unavailable",
        ) from error

    try:
        job_id = create_and_queue_ingestion(
            database_session=database_session,
            original_filename=storage_metadata[
                "original_filename"
            ],
            stored_filename=storage_metadata[
                "storage_reference"
            ],
            file_size=storage_metadata[
                "size_bytes"
            ],
            checksum_sha256=storage_metadata[
                "sha256"
            ],
        )

    except Exception as error:
        raise HTTPException(
            status_code=503,
            detail="Ingestion queue is unavailable",
        ) from error

    return QueuedIngestionResponse(
        job_id=job_id,
        status="queued",
        message="Ingestion queued",
    )