from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.models.database_models import RejectedRecord
from app.schemas.async_ingestion import (
    IngestionJobStatusResponse,
    RejectionListResponse,
    RejectionReason,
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
    description=(
        "Returns the current ingestion status and "
        "processed, accepted, and rejected record counts."
    ),
    responses={
        404: {
            "description": "Ingestion job not found"
        },
    },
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


@router.get(
    "/{job_id}/rejections",
    response_model=RejectionListResponse,
    summary="Get rejected ingestion records",
    description=(
        "Returns rejected records in stable order "
        "with limit and offset pagination."
    ),
    responses={
        404: {
            "description": "Ingestion job not found"
        },
        422: {
            "description": (
                "Invalid pagination parameters"
            )
        },
    },
)
def get_ingestion_rejections(
    job_id: str,
    limit: int = Query(
        default=50,
        ge=1,
        le=200,
    ),
    offset: int = Query(
        default=0,
        ge=0,
    ),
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

    normalised_job_id = str(job.job_id)

    total = database_session.scalar(
        select(func.count())
        .select_from(RejectedRecord)
        .where(
            RejectedRecord.job_id
            == normalised_job_id
        )
    )

    rows = database_session.scalars(
        select(RejectedRecord)
        .where(
            RejectedRecord.job_id
            == normalised_job_id
        )
        .order_by(
            RejectedRecord.row_number.asc(),
            RejectedRecord.id.asc(),
        )
        .offset(offset)
        .limit(limit)
    ).all()

    rejections = [
        RejectionReason(
            record_index=row.row_number,
            source_line=None,
            field_path=None,
            reason_code="VALIDATION_ERROR",
            message=row.error_reason,
        )
        for row in rows
    ]

    return RejectionListResponse(
        job_id=normalised_job_id,
        total=total or 0,
        limit=limit,
        offset=offset,
        rejections=rejections,
    )


@router.post(
    "/{job_id}/retry",
    response_model=RetryIngestionResponse,
    summary="Retry a failed ingestion job",
    description=(
        "Queues a failed ingestion job for another "
        "processing attempt. Running or non-failed "
        "jobs cannot be retried."
    ),
    responses={
        404: {
            "description": "Ingestion job not found"
        },
        409: {
            "description": (
                "Ingestion job cannot currently "
                "be retried"
            )
        },
        503: {
            "description": (
                "Ingestion queue is unavailable"
            )
        },
    },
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
            detail=(
                "Only failed ingestion jobs "
                "can be retried"
            ),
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