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

    Security validation is performed before the file
    is sent to the ingestion service.
    """

    try:
        await validate_uploaded_file(file)

    except FileSecurityError as exc:
        error_message = str(exc)

        if error_message.startswith("UPLOAD-005"):
            raise HTTPException(
                status_code=413,
                detail=error_message,
            ) from exc

        if error_message.startswith("UPLOAD-002"):
            raise HTTPException(
                status_code=400,
                detail="Only CSV files are allowed",
            ) from exc

        if error_message.startswith("UPLOAD-003"):
            raise HTTPException(
                status_code=415,
                detail=error_message,
            ) from exc

        raise HTTPException(
            status_code=400,
            detail=error_message,
        ) from exc

    return await process_upload(file)
