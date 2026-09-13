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


router = APIRouter(
    prefix="/api/files",
    tags=["files"],
)


@router.post(
    "/upload",
    response_model=QueuedIngestionResponse,
    status_code=202,
    summary="Upload and queue a file for ingestion",
)
async def upload_file(
    file: UploadFile = File(...),
    database_session: Session = Depends(get_db),
):
    try:
        upload_metadata = await validate_uploaded_file(file)

    except FileSecurityError as error:
        error_message = str(error)

        if error_message.startswith("UPLOAD-001"):
            status_code = 400
            detail = "No file provided"
        elif error_message.startswith("UPLOAD-002"):
            status_code = 400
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
        job_id = create_and_queue_ingestion(
            database_session=database_session,
            original_filename=upload_metadata[
                "original_filename"
            ],
            stored_filename=upload_metadata[
                "safe_filename"
            ],
            file_size=upload_metadata["size_bytes"],
            checksum_sha256=upload_metadata["sha256"],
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