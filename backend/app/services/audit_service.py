import json
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.database_models import (
    AuditEvent,
    IngestionJob,
)
from app.services.audit_security import (
    sanitise_audit_details,
)


MAX_AUDIT_PAGE_SIZE = 200


def _normalise_job_id(job_id: str) -> str:
    """Validate and normalise an ingestion-job UUID."""

    try:
        return str(UUID(str(job_id)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError(
            "job_id must be a valid UUID"
        ) from exc


def _clean_required_text(
    value: Any,
    field_name: str,
    maximum_length: int,
) -> str:
    """Validate a required bounded text field."""

    cleaned_value = str(value or "").strip()

    if not cleaned_value:
        raise ValueError(
            f"{field_name} cannot be empty"
        )

    if len(cleaned_value) > maximum_length:
        raise ValueError(
            f"{field_name} cannot exceed "
            f"{maximum_length} characters"
        )

    return cleaned_value


def _normalise_event_details(
    event_details: dict[str, Any] | None,
) -> dict[str, Any]:
    """
    Return an independent JSON-compatible details dictionary.

    Sensitive fields are removed before audit details are persisted.
    """

    if event_details is None:
        return {}

    if not isinstance(event_details, dict):
        raise ValueError(
            "event_details must be a dictionary"
        )

    safe_details = sanitise_audit_details(
        event_details
    )

    try:
        serialised_details = json.dumps(
            safe_details,
            sort_keys=True,
            ensure_ascii=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "event_details must contain JSON-compatible values"
        ) from exc

    deserialised_details = json.loads(
        serialised_details
    )

    return deserialised_details

def record_audit_event(
    database_session: Session,
    actor: str,
    action: str,
    job_id: str | None = None,
    event_details: dict[str, Any] | None = None,
) -> AuditEvent:
    """
    Append one audit event.

    When a job is supplied, its identifier is also retained inside
    event_details. The relational job_id may later become NULL when
    the job is deleted, while target_job_id remains available for
    historical lookup.
    """

    cleaned_actor = _clean_required_text(
        value=actor,
        field_name="actor",
        maximum_length=255,
    )
    cleaned_action = _clean_required_text(
        value=action,
        field_name="action",
        maximum_length=100,
    )
    cleaned_details = _normalise_event_details(
        event_details
    )

    normalised_job_id = None

    if job_id is not None:
        normalised_job_id = _normalise_job_id(job_id)

        ingestion_job = database_session.get(
            IngestionJob,
            normalised_job_id,
        )

        if ingestion_job is None:
            raise ValueError(
                f"Ingestion job "
                f"{normalised_job_id} does not exist"
            )

        supplied_target_job_id = cleaned_details.get(
            "target_job_id"
        )

        if (
            supplied_target_job_id is not None
            and str(supplied_target_job_id)
            != normalised_job_id
        ):
            raise ValueError(
                "event_details.target_job_id does not "
                "match job_id"
            )

        cleaned_details["target_job_id"] = (
            normalised_job_id
        )

    audit_event = AuditEvent(
        job_id=normalised_job_id,
        actor=cleaned_actor,
        action=cleaned_action,
        event_details=cleaned_details,
    )

    try:
        database_session.add(audit_event)
        database_session.commit()
        database_session.refresh(audit_event)

        return audit_event

    except Exception:
        database_session.rollback()
        raise


def get_audit_event(
    database_session: Session,
    audit_event_id: int,
) -> AuditEvent | None:
    """Retrieve one audit event by primary key."""

    if (
        type(audit_event_id) is not int
        or audit_event_id < 1
    ):
        raise ValueError(
            "audit_event_id must be a positive integer"
        )

    return database_session.get(
        AuditEvent,
        audit_event_id,
    )


def get_audit_event_page(
    database_session: Session,
    limit: int = 50,
    offset: int = 0,
    job_id: str | None = None,
    actor: str | None = None,
    action: str | None = None,
) -> tuple[list[AuditEvent], int]:
    """
    Return a filtered, newest-first page of audit events.

    Job filtering also checks event_details.target_job_id so events
    remain discoverable after their ingestion job is deleted.
    """

    if (
        type(limit) is not int
        or limit < 1
        or limit > MAX_AUDIT_PAGE_SIZE
    ):
        raise ValueError(
            f"limit must be between 1 and "
            f"{MAX_AUDIT_PAGE_SIZE}"
        )

    if type(offset) is not int or offset < 0:
        raise ValueError(
            "offset must be a non-negative integer"
        )

    conditions = []

    if job_id is not None:
        normalised_job_id = _normalise_job_id(job_id)

        conditions.append(
            or_(
                AuditEvent.job_id == normalised_job_id,
                AuditEvent.event_details[
                    "target_job_id"
                ].astext
                == normalised_job_id,
            )
        )

    if actor is not None:
        cleaned_actor = _clean_required_text(
            value=actor,
            field_name="actor",
            maximum_length=255,
        )

        conditions.append(
            AuditEvent.actor == cleaned_actor
        )

    if action is not None:
        cleaned_action = _clean_required_text(
            value=action,
            field_name="action",
            maximum_length=100,
        )

        conditions.append(
            AuditEvent.action == cleaned_action
        )

    count_statement = select(
        func.count(AuditEvent.id)
    )

    page_statement = select(AuditEvent)

    if conditions:
        count_statement = count_statement.where(
            *conditions
        )
        page_statement = page_statement.where(
            *conditions
        )

    total = database_session.scalar(
        count_statement
    )

    audit_events = list(
        database_session.scalars(
            page_statement
            .order_by(
                AuditEvent.created_at.desc(),
                AuditEvent.id.desc(),
            )
            .offset(offset)
            .limit(limit)
        ).all()
    )

    return audit_events, int(total or 0)
