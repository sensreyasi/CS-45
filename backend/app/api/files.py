from fastapi import APIRouter, File, HTTPException, UploadFile

from app.schemas.ingestion import IngestionResponse
from app.services.csv_parser import CSVParseError
from app.services.file_security import (
    FileSecurityError,
    validate_uploaded_file,
)
from app.services.ingestion_service import process_upload


router = APIRouter(
    prefix="/api/files",
    tags=["files"]
)


@router.post("/upload", response_model=IngestionResponse)
async def upload_file(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="No file provided"
        )

    try:
        # Ankush security validation runs first.
        await validate_uploaded_file(file)

        # Security validation resets the file pointer,
        # so Pallavi's ingestion service can read the file.
        return await process_upload(file)

    except FileSecurityError as error:
        error_message = str(error)

        if error_message.startswith("UPLOAD-005"):
            raise HTTPException(
                status_code=413,
                detail=error_message
            ) from error

        if error_message.startswith("UPLOAD-002"):
            raise HTTPException(
                status_code=400,
                detail="Only CSV files are allowed"
            ) from error

        if error_message.startswith("UPLOAD-003"):
            raise HTTPException(
                status_code=415,
                detail=error_message
            ) from error

        if error_message.startswith("UPLOAD-004"):
            raise HTTPException(
                status_code=400,
                detail="CSV file is empty"
            ) from error

        raise HTTPException(
            status_code=400,
            detail=error_message
        ) from error

    except CSVParseError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        ) from error
