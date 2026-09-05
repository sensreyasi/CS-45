from uuid import uuid4

from fastapi import UploadFile

from app.schemas.ingestion import IngestionResponse
from app.services.csv_parser import process_csv
from app.services.record_validator import (
    validate_record,
    validate_required_columns,
)


async def process_upload(file: UploadFile) -> IngestionResponse:
    job_id = str(uuid4())
    filename = file.filename or "uploaded.csv"

    content = await file.read()

    result = process_csv(
        content=content,
        filename=filename,
        validator=validate_record,
    )

    validate_required_columns(
        result["metadata"]["columns"]
    )

    return IngestionResponse(
        job_id=job_id,
        filename=filename,
        status="completed",
        total_records=result["total_records"],
        accepted_records=result["accepted_count"],
        rejected_records=result["rejected_count"],
    )