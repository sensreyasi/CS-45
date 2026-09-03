from fastapi import APIRouter, File, HTTPException, UploadFile

from app.schemas.ingestion import IngestionResponse
from app.services.file_security import (
    FileSecurityError,
    validate_uploaded_file,
)
from app.services.ingestion_service import process_upload


router = APIRouter(
    prefix="/api/files",
    tags=["files"],
)


@router.post("/upload", response_model=IngestionResponse)
async def upload_file(file: UploadFile = File(...)):
    """
    Upload a CSV file.

    File security validation is performed before the file
    is sent to the ingestion service.
    """

    try:
        await validate_uploaded_file(file)

    except FileSecurityError as exc:
        error_message = str(exc)

        # File too large
        if error_message.startswith("UPLOAD-005"):
            raise HTTPException(
                status_code=413,
                detail=error_message,
            ) from exc

        # Unsupported extension or MIME/content type
        if error_message.startswith(("UPLOAD-002", "UPLOAD-003")):
            raise HTTPException(
                status_code=415,
                detail=error_message,
            ) from exc

        # All other malformed or unsafe uploads
        raise HTTPException(
            status_code=400,
            detail=error_message,
        ) from exc

    # Security validation passed.
    # validate_uploaded_file() resets the file pointer,
    # so process_upload() can read the file normally.
    return await process_upload(file)
