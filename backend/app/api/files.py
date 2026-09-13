from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    UploadFile,
)
from sqlalchemy.orm import Session


from app.database.connection import get_db
from app.auth.security import require_role
from app.schemas.ingestion import IngestionResponse
from app.services.csv_parser import CSVParseError
from app.services.file_security import (
    FileSecurityError,
    validate_uploaded_file,
)
from app.services.ingestion_service import process_upload
from app.services.safe_messages import sanitise_rejection_message
from app.services.record_validator import CSVValidationError


router = APIRouter(
    prefix="/api/files",
    tags=["files"],
)


@router.post(
    "/upload",
    response_model=IngestionResponse,
    summary="Upload and ingest a CSV file",
    description=(
        "Validates a CSV upload, parses and validates its records, "
        "persists the ingestion result in PostgreSQL, and returns "
        "the completed ingestion summary."
    ),
    responses={
        400: {
            "description": "Invalid CSV filename, content, or structure"
        },
        413: {
            "description": "Uploaded file exceeds the 10 MiB limit"
        },
        415: {
            "description": "Unsupported upload content type"
        },
    },
)
async def upload_file(
    file: UploadFile = File(...),
    database_session: Session = Depends(get_db),
    current_user: dict = Depends(require_role("ADMIN")),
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

    try:
        return await process_upload(
            file=file,
            database_session=database_session,
            upload_metadata=upload_metadata,
        )
    except (CSVParseError, CSVValidationError) as error:
        raise HTTPException(
            status_code=400,
            detail=sanitise_rejection_message(str(error)),
        ) from error