from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.async_ingestion import (
    IngestionJobStatusResponse,
    RetryIngestionResponse,
)
from app.services.database_service import get_ingestion_job
from app.tasks.ingestion_tasks import process_ingestion_job


router = APIRouter(
    prefix="/api/v1/ingestions",
    tags=["ingestions"],
)


@router.get(
    "/{job_id}",
    response_model=IngestionJobStatusResponse,
    summary="Get ingestion job status",
)
def get_ingestion_status(
    job_id: str,
    database_session: Session = Depends(get_db),
):
    try:
        job = get_ingestion_job(
            database_session=database_session,
            job_id=job_id,
        )
    except ValueError:
        raise HTTPException(
            status_code=404,
            detail="Ingestion job not found",
        )

    if job is None:
        raise HTTPException(
            status_code=404,
            detail="Ingestion job not found",
        )

    return IngestionJobStatusResponse(
        job_id=str(job.job_id),
        status=job.status,
        processed_records=job.total_records or 0,
        accepted_records=job.accepted_records or 0,
        rejected_records=job.rejected_records or 0,
    )


@router.post(
    "/{job_id}/retry",
    response_model=RetryIngestionResponse,
    summary="Retry a failed ingestion job",
)
def retry_ingestion(
    job_id: str,
    database_session: Session = Depends(get_db),
):
    try:
        job = get_ingestion_job(
            database_session=database_session,
            job_id=job_id,
        )
    except ValueError:
        raise HTTPException(
            status_code=404,
            detail="Ingestion job not found",
        )

    if job is None:
        raise HTTPException(
            status_code=404,
            detail="Ingestion job not found",
        )

    if job.status == "running":
        raise HTTPException(
            status_code=409,
            detail="Ingestion job is already running",
        )

    if job.status != "failed":
        raise HTTPException(
            status_code=409,
            detail="Only failed ingestion jobs can be retried",
        )

    try:
        process_ingestion_job.delay(job_id)
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Ingestion queue is unavailable",
        )

    return RetryIngestionResponse(
        job_id=str(job.job_id),
        status="queued",
        message="Ingestion retry queued",
    )