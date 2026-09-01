from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.schemas.ingestion import IngestionResponse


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

    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=400,
            detail="Only CSV files are allowed"
        )

    job_id = str(uuid4())

    return IngestionResponse(
        job_id=job_id,
        filename=file.filename,
        status="received",
        total_records=0,
        accepted_records=0,
        rejected_records=0
    )