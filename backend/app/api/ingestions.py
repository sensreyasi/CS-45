# FastAPI intentionally uses dependency calls in parameter defaults.
# ruff: noqa: B008

from collections.abc import Callable
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
)
from sqlalchemy.orm import Session

from app.auth.authorization_contract import (
    AuthorizationPort,
    Principal,
    load_job_after_authorization,
)
from app.auth.resource_policy import (
    DatabaseAuthorizationPolicy,
)
from app.auth.security import (
    get_current_principal,
    require_principal_role,
)
from app.database.connection import get_db
from app.schemas.async_ingestion import (
    IngestionJobStatusResponse,
    RejectionListResponse,
    RejectionReason,
    RetryIngestionResponse,
)
from app.services.checkpoint_service import (
    prepare_job_retry,
    update_job_status,
)
from app.services.database_service import (
    get_ingestion_job,
)
from app.services.dataset_permission_service import (
    SqlAlchemyDatasetScopeReader,
)
from app.services.job_recovery_lock import try_job_lock
from app.services.rejection_service import (
    get_rejection_page,
)
from app.services.runtime_audit_service import (
    INGESTION_RECOVERED,
    INGESTION_RETRIED,
    emit_ingestion_audit_event,
)
from app.services.safe_messages import (
    sanitise_rejection_message,
)
from app.tasks.ingestion_tasks import (
    process_ingestion_job,
)

router = APIRouter(
    prefix="/api/v1/ingestions",
    tags=["ingestions"],
)


def get_authorization_policy(
    database_session: Session = Depends(get_db),
) -> AuthorizationPort:
    """Build the database-backed Week 8 policy for one request."""

    return DatabaseAuthorizationPolicy(
        SqlAlchemyDatasetScopeReader(
            database_session
        )
    )


def _job_loader(
    database_session: Session,
) -> Callable[[str], Any | None]:
    def load(job_id: str) -> Any | None:
        return get_ingestion_job(
            database_session=database_session,
            job_id=job_id,
        )

    return load


@router.get(
    "/{job_id}",
    response_model=IngestionJobStatusResponse,
    summary="Get ingestion job status",
    description=(
        "Returns the current ingestion status and "
        "total, processed, accepted, rejected, "
        "and error counts."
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
    principal: Principal = Depends(
        get_current_principal
    ),
    authorization: AuthorizationPort = Depends(
        get_authorization_policy
    ),
):
    try:
        job = load_job_after_authorization(
            principal=principal,
            job_id=job_id,
            authorization=authorization,
            load_job=_job_loader(
                database_session
            ),
        )

    except ValueError:
        raise HTTPException(
            status_code=404,
            detail="Ingestion job not found",
        )

    return IngestionJobStatusResponse(
        job_id=str(job.job_id),
        status=job.status,
        total_records=job.total_records or 0,
        processed_records=(
            job.processed_records or 0
        ),
        accepted_records=(
            job.accepted_records or 0
        ),
        rejected_records=(
            job.rejected_records or 0
        ),
        skipped_records=getattr(job, "skipped_records", 0) or 0,
        error_count=job.error_count or 0,
    )


@router.get(
    "/{job_id}/rejections",
    response_model=RejectionListResponse,
    summary="Get rejected ingestion records",
    description=(
        "Returns rejected records in stable order "
        "with structured rejection reasons and "
        "limit/offset pagination."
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
    principal: Principal = Depends(
        get_current_principal
    ),
    authorization: AuthorizationPort = Depends(
        get_authorization_policy
    ),
):
    authorization.require_job_read(
        principal,
        job_id,
    )

    try:
        rows, total = get_rejection_page(
            database_session=database_session,
            job_id=job_id,
            limit=limit,
            offset=offset,
        )

    except ValueError:
        raise HTTPException(
            status_code=404,
            detail="Ingestion job not found",
        )

    rejections: list[RejectionReason] = []

    for row in rows:
        structured_errors = sorted(
            row.validation_errors or [],
            key=lambda error: (
                error.id or 0
            ),
        )

        if structured_errors:
            for error in structured_errors:
                rejections.append(
                    RejectionReason(
                        record_index=(
                            row.row_number
                        ),
                        source_line=(
                            error.source_line
                            if (
                                error.source_line
                                is not None
                            )
                            else row.source_line
                        ),
                        field_path=(
                            error.field_path
                        ),
                        reason_code=(
                            error.reason_code
                        ),
                        message=sanitise_rejection_message(
                            error.message
                        ),
                    )
                )

            continue

        rejections.append(
            RejectionReason(
                record_index=row.row_number,
                source_line=row.source_line,
                field_path=None,
                reason_code=(
                    "VALIDATION_ERROR"
                ),
                message=sanitise_rejection_message(
                    row.error_reason
                ),
            )
        )

    return RejectionListResponse(
        job_id=job_id,
        total=total,
        limit=limit,
        offset=offset,
        rejections=rejections,
    )


@router.post(
    "/{job_id}/retry",
    response_model=RetryIngestionResponse,
    summary="Retry a failed ingestion job",
    description=(
        "Prepares a failed ingestion job for "
        "checkpoint-safe retry and queues only "
        "its job ID."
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
    principal: Principal = Depends(
        require_principal_role("ADMIN")
    ),
    authorization: AuthorizationPort = Depends(
        get_authorization_policy
    ),
):
    authorization.require_job_read(
        principal,
        job_id,
    )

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

    if job.status in {
        "running",
        "processing",
    }:
        raise HTTPException(
            status_code=409,
            detail=(
                "Ingestion job is already running"
            ),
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
        queued_job = prepare_job_retry(
            database_session=database_session,
            job_id=job_id,
        )

    except ValueError:
        raise HTTPException(
            status_code=409,
            detail=(
                "Ingestion job cannot currently "
                "be retried"
            ),
        )

    queued_job_id = str(
        queued_job.job_id
    )

    try:
        process_ingestion_job.delay(
            queued_job_id
        )

    except Exception:  # noqa: BLE001
        try:
            update_job_status(
                database_session=(
                    database_session
                ),
                job_id=queued_job_id,
                status="failed",
                error_message=(
                    "Queue submission failed"
                ),
            )

        except Exception:  # noqa: BLE001
            database_session.rollback()

        raise HTTPException(
            status_code=503,
            detail=(
                "Ingestion queue is unavailable"
            ),
        )

    emit_ingestion_audit_event(
        database_session=database_session,
        job_id=queued_job_id,
        action=INGESTION_RETRIED,
        actor=principal.sub,
        event_details={
            "resulting_status": "queued",
        },
    )

    return RetryIngestionResponse(
        job_id=queued_job_id,
        status="queued",
        message="Ingestion retry queued",
    )


@router.post(
    "/{job_id}/recover",
    response_model=RetryIngestionResponse,
    summary="Recover a queued or interrupted ingestion job",
    description=(
        "Requeues a queued or interrupted job only when no worker holds "
        "the job's exclusive database lock. Committed checkpoints and "
        "record counts are preserved."
    ),
    responses={
        404: {"description": "Ingestion job not found"},
        409: {"description": "The job is active or cannot be recovered"},
        503: {"description": "Ingestion queue is unavailable"},
    },
)
def recover_interrupted_ingestion(
    job_id: str,
    database_session: Session = Depends(get_db),
    principal: Principal = Depends(
        require_principal_role("ADMIN")
    ),
    authorization: AuthorizationPort = Depends(
        get_authorization_policy
    ),
):
    """Republish a queued job or resume an interrupted worker."""

    authorization.require_job_read(
        principal,
        job_id,
    )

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

    recoverable_statuses = {"queued", "processing", "running"}
    if job.status not in recoverable_statuses:
        raise HTTPException(
            status_code=409,
            detail="Only queued or interrupted jobs can be recovered",
        )

    with try_job_lock(job_id) as acquired:
        if not acquired:
            raise HTTPException(
                status_code=409,
                detail="Ingestion job is already running",
            )

        database_session.expire_all()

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

        if job.status not in recoverable_statuses:
            raise HTTPException(
                status_code=409,
                detail="Ingestion job cannot currently be recovered",
            )

        was_queued = job.status == "queued"
        if was_queued:
            queued_job_id = str(job.job_id)
        else:
            update_job_status(
                database_session=database_session,
                job_id=job_id,
                status="failed",
                error_message="Worker execution interrupted",
            )

            queued_job = prepare_job_retry(
                database_session=database_session,
                job_id=job_id,
            )
            queued_job_id = str(queued_job.job_id)

    try:
        process_ingestion_job.delay(
            queued_job_id
        )
    except Exception:  # noqa: BLE001
        # A queued job may already have a message in the broker.
        # Keep it eligible to run or be recovered again.
        if not was_queued:
            try:
                update_job_status(
                    database_session=database_session,
                    job_id=queued_job_id,
                    status="failed",
                    error_message=(
                        "Queue submission failed"
                    ),
                )
            except Exception:  # noqa: BLE001
                database_session.rollback()

        raise HTTPException(
            status_code=503,
            detail=(
                "Ingestion queue is unavailable"
            ),
        )

    emit_ingestion_audit_event(
        database_session=database_session,
        job_id=queued_job_id,
        action=INGESTION_RECOVERED,
        actor=principal.sub,
        event_details={
            "resulting_status": "queued",
            "recovery_reason": (
                "queued_job_republished" if was_queued else "worker_execution_interrupted"
            ),
        },
    )

    return RetryIngestionResponse(
        job_id=queued_job_id,
        status="queued",
        message="Interrupted ingestion recovery queued",
    )
