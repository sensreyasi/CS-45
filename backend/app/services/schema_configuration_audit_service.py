"""Audit emission for schema-configuration lifecycle events."""

import logging
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.services.audit_service import record_audit_event

logger = logging.getLogger(__name__)

SYSTEM_ACTOR = "system"

SCHEMA_CONFIGURATION_CREATED = "SCHEMA_CONFIGURATION_CREATED"
SCHEMA_CONFIGURATION_VERSION_CREATED = "SCHEMA_CONFIGURATION_VERSION_CREATED"
SCHEMA_CONFIGURATION_SAMPLE_VALIDATED = "SCHEMA_CONFIGURATION_SAMPLE_VALIDATED"
SCHEMA_CONFIGURATION_SELECTED = "SCHEMA_CONFIGURATION_SELECTED"
SCHEMA_CONFIGURATION_ACTIVATED = "SCHEMA_CONFIGURATION_ACTIVATED"
SCHEMA_CONFIGURATION_DEACTIVATED = "SCHEMA_CONFIGURATION_DEACTIVATED"
SCHEMA_CONFIGURATION_ACCESS_DENIED = "SCHEMA_CONFIGURATION_ACCESS_DENIED"


def _normalise_identifier(
    value: UUID | str,
    field_name: str,
) -> str:
    try:
        return str(UUID(str(value)))
    except (
        TypeError,
        ValueError,
        AttributeError,
    ) as error:
        raise ValueError(f"{field_name} must be a valid UUID") from error


def emit_schema_configuration_audit_event(
    *,
    database_session: Session,
    action: str,
    actor: str | None,
    configuration_id: UUID | str | None = None,
    configuration_version_id: UUID | str | None = None,
    job_id: str | None = None,
    event_details: dict[str, Any] | None = None,
) -> bool:
    """
    Persist one sanitised schema lifecycle event.

    Audit failures are logged and rolled back without replacing
    the primary API or ingestion result.
    """

    details = dict(event_details or {})

    try:
        if configuration_id is not None:
            details["target_schema_configuration_id"] = _normalise_identifier(
                configuration_id,
                "configuration_id",
            )

        if configuration_version_id is not None:
            details["target_schema_configuration_version_id"] = _normalise_identifier(
                configuration_version_id,
                "configuration_version_id",
            )

        cleaned_actor = str(actor or "").strip() or SYSTEM_ACTOR

        record_audit_event(
            database_session=database_session,
            actor=cleaned_actor,
            action=action,
            job_id=job_id,
            event_details=details,
        )

    except Exception:
        logger.exception(
            "Failed to emit schema configuration audit event",
            extra={
                "audit_action": action,
            },
        )
        database_session.rollback()
        return False

    return True
