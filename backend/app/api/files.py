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
from app.services.json_reader import (
    JSONParseError,
    JSONStructureError,
)
from app.services.record_validator import CSVValidationError


router = APIRouter(
    prefix="/api/files",
    tags=["files"],
)


@router.post(
    "/upload",
    response_model=IngestionResponse,
    summary="Upload and ingest a data file",
    description=(
        "Validates a CSV, JSON, or NDJSON upload, "
        "parses and validates its records, persists "
        "the ingestion result in PostgreSQL, and "
        "returns the completed ingestion summary."
    ),
    responses={
        400: {
            "description": (
                "Invalid filename, content, "
                "structure, or record format"
            )
        },
        413: {
            "description": (
                "Uploaded file exceeds the "
                "10 MiB limit"
            )
        },
        415: {
            "description": (
                "Unsupported upload content type"
            )
        },
    },
)
async def upload_file(
    file: UploadFile = File(...),
    database_session: Session = Depends(get_db),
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

            # Preserve the existing API response expected
            # by current clients and regression tests.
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
        )

    except (
        CSVParseError,
        CSVValidationError,
        JSONParseError,
        JSONStructureError,
    ) as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error