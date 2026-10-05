"""Automatic audit emission for ingestion lifecycle events."""

import logging
from typing import Any

from sqlalchemy.orm import Session

from app.services.audit_service import record_audit_event

logger = logging.getLogger(__name__)

SYSTEM_ACTOR = "system"
WORKER_ACTOR = "celery-worker"

INGESTION_QUEUED = "INGESTION_QUEUED"
INGESTION_RETRIED = "INGESTION_RETRIED"
INGESTION_RECOVERED = "INGESTION_RECOVERED"
INGESTION_STARTED = "INGESTION_STARTED"
INGESTION_COMPLETED = "INGESTION_COMPLETED"
INGESTION_FAILED = "INGESTION_FAILED"


def emit_ingestion_audit_event(
    *,
    database_session: Session,
    job_id: str,
    action: str,
    actor: str | None = None,
    event_details: dict[str, Any] | None = None,
) -> bool:
    """
    Persist a sanitised ingestion audit event.

    Audit failures are logged without replacing the ingestion result.
    The audit service performs validation and removes sensitive keys.
    """

    cleaned_actor = str(actor or "").strip() or SYSTEM_ACTOR

    try:
        record_audit_event(
            database_session=database_session,
            actor=cleaned_actor,
            action=action,
            job_id=job_id,
            event_details=event_details,
        )
    except Exception:
        logger.exception(
            "Failed to emit ingestion audit event",
            extra={
                "audit_action": action,
                "target_job_id": job_id,
            },
        )
        database_session.rollback()
        return False

    return True
