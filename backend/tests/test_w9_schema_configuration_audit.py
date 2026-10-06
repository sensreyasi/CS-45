"""Tests for schema-configuration lifecycle audit emission."""

from unittest.mock import Mock, patch
from uuid import uuid4

from app.services.schema_configuration_audit_service import (
    SCHEMA_CONFIGURATION_CREATED,
    SCHEMA_CONFIGURATION_SELECTED,
    emit_schema_configuration_audit_event,
)


def test_schema_audit_forwards_safe_lifecycle_context():
    database_session = Mock()
    configuration_id = uuid4()
    version_id = uuid4()
    job_id = str(uuid4())

    with patch(
        "app.services.schema_configuration_audit_service.record_audit_event"
    ) as record_event:
        result = emit_schema_configuration_audit_event(
            database_session=database_session,
            action=SCHEMA_CONFIGURATION_SELECTED,
            actor="w9-admin-01",
            configuration_id=configuration_id,
            configuration_version_id=version_id,
            job_id=job_id,
            event_details={
                "source_format": "tsv",
            },
        )

    assert result is True

    record_event.assert_called_once_with(
        database_session=database_session,
        actor="w9-admin-01",
        action=SCHEMA_CONFIGURATION_SELECTED,
        job_id=job_id,
        event_details={
            "source_format": "tsv",
            "target_schema_configuration_id": (str(configuration_id)),
            ("target_schema_configuration_version_id"): str(version_id),
        },
    )

    database_session.rollback.assert_not_called()


def test_schema_audit_failure_does_not_replace_primary_result():
    database_session = Mock()

    with patch(
        "app.services.schema_configuration_audit_service.record_audit_event",
        side_effect=RuntimeError("private database detail"),
    ):
        result = emit_schema_configuration_audit_event(
            database_session=database_session,
            action=SCHEMA_CONFIGURATION_CREATED,
            actor="w9-admin-01",
            configuration_id=uuid4(),
        )

    assert result is False
    database_session.rollback.assert_called_once()


def test_schema_audit_rejects_invalid_identifier_safely():
    database_session = Mock()

    with patch(
        "app.services.schema_configuration_audit_service.record_audit_event"
    ) as record_event:
        result = emit_schema_configuration_audit_event(
            database_session=database_session,
            action=SCHEMA_CONFIGURATION_CREATED,
            actor="w9-admin-01",
            configuration_id="not-a-uuid",
        )

    assert result is False
    record_event.assert_not_called()
    database_session.rollback.assert_called_once()
