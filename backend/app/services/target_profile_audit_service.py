"""Audit emission for target-profile lifecycle events."""

import logging
from typing import Any
from uuid import UUID

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.services.audit_security import sanitise_audit_details
from app.services.audit_service import record_audit_event

logger = logging.getLogger(__name__)

SYSTEM_ACTOR = "system"

TARGET_PROFILE_CREATED = "TARGET_PROFILE_CREATED"
TARGET_PROFILE_VERSION_CREATED = "TARGET_PROFILE_VERSION_CREATED"
TARGET_PROFILE_ACTIVATED = "TARGET_PROFILE_ACTIVATED"
TARGET_PROFILE_DEACTIVATED = "TARGET_PROFILE_DEACTIVATED"
TARGET_PROFILE_SELECTED = "TARGET_PROFILE_SELECTED"
TARGET_RECORDS_PERSISTED = "TARGET_RECORDS_PERSISTED"
TARGET_PROMOTION_FAILED = "TARGET_PROMOTION_FAILED"
TARGET_RECORDS_VIEWED = "TARGET_RECORDS_VIEWED"


def _normalise_identifier(
    value: UUID | str,
    field_name: str,
) -> str:
    """Validate and normalise a UUID identifier."""
    try:
        return str(UUID(str(value)))
    except (
        TypeError,
        ValueError,
        AttributeError,
    ) as error:
        raise ValueError(
            f"{field_name} must be a valid UUID"
        ) from error


def emit_target_profile_audit_event(
    *,
    database_session: Session,
    action: str,
    actor: str | None,
    target_profile_id: UUID | str | None = None,
    target_profile_version_id: UUID | str | None = None,
    job_id: str | None = None,
    event_details: dict[str, Any] | None = None,
) -> bool:
    """
    Persist a sanitised target-profile lifecycle audit event.

    Returns False if audit emission fails, allowing the caller to
    handle the failure according to the security requirements of
    the operation.
    """
    details = sanitise_audit_details(
        dict(event_details or {})
    )

    try:
        if target_profile_id is not None:
            details["target_profile_id"] = _normalise_identifier(
                target_profile_id,
                "target_profile_id",
            )

        if target_profile_version_id is not None:
            details["target_profile_version_id"] = (
                _normalise_identifier(
                    target_profile_version_id,
                    "target_profile_version_id",
                )
            )

        cleaned_actor = str(actor or "").strip() or SYSTEM_ACTOR

        record_audit_event(
            database_session=database_session,
            actor=cleaned_actor,
            action=action,
            job_id=job_id,
            event_details=details,
        )

    except (
        TypeError,
        ValueError,
        RuntimeError,
        SQLAlchemyError,
    ):
        logger.error(
            "Failed to emit target-profile audit event",
            extra={"audit_action": action},
        )
        database_session.rollback()
        return False

    return True