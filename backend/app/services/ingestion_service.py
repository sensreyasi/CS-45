from uuid import uuid4

from fastapi import UploadFile

from app.schemas.ingestion import IngestionResponse


async def process_upload(file: UploadFile) -> IngestionResponse:
    job_id = str(uuid4())

    return IngestionResponse(
        job_id=job_id,
        filename=file.filename,
        status="received",
        total_records=0,
        accepted_records=0,
        rejected_records=0
    )