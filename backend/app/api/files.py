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
from app.services.ingestion_service import process_upload
from app.services.record_validator import CSVValidationError


router = APIRouter(
    prefix="/api/files",
    tags=["files"],
)


@router.post("/upload", response_model=IngestionResponse)
async def upload_file(
    file: UploadFile = File(...),
    database_session: Session = Depends(get_db),
):
    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="No file provided",
        )

    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=400,
            detail="Only CSV files are allowed",
        )

    try:
        return await process_upload(
            file=file,
            database_session=database_session,
        )
    except (CSVParseError, CSVValidationError) as error:
        raise HTTPException(
            status_code=400,
            detail=str(error),
        ) from error