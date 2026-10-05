from unittest.mock import Mock, patch
from uuid import uuid4

from app.services.runtime_audit_service import (
    INGESTION_QUEUED,
    SYSTEM_ACTOR,
    emit_ingestion_audit_event,
)


def test_runtime_audit_records_sanitised_job_event():
    database_session = Mock()
    job_id = str(uuid4())

    with patch(
        "app.services.runtime_audit_service.record_audit_event"
    ) as record_audit_event:
        result = emit_ingestion_audit_event(
            database_session=database_session,
            job_id=job_id,
            action=INGESTION_QUEUED,
            actor="admin-01",
            event_details={
                "source_format": "tsv",
                "token": "must-not-be-used-directly",
            },
        )

    assert result is True

    record_audit_event.assert_called_once_with(
        database_session=database_session,
        actor="admin-01",
        action=INGESTION_QUEUED,
        job_id=job_id,
        event_details={
            "source_format": "tsv",
            "token": "must-not-be-used-directly",
        },
    )


def test_runtime_audit_uses_system_actor_when_missing():
    database_session = Mock()
    job_id = str(uuid4())

    with patch(
        "app.services.runtime_audit_service.record_audit_event"
    ) as record_audit_event:
        result = emit_ingestion_audit_event(
            database_session=database_session,
            job_id=job_id,
            action=INGESTION_QUEUED,
        )

    assert result is True
    assert record_audit_event.call_args.kwargs["actor"] == SYSTEM_ACTOR


def test_runtime_audit_failure_does_not_replace_operation():
    database_session = Mock()

    with patch(
        "app.services.runtime_audit_service.record_audit_event",
        side_effect=RuntimeError("database unavailable"),
    ):
        result = emit_ingestion_audit_event(
            database_session=database_session,
            job_id=str(uuid4()),
            action=INGESTION_QUEUED,
        )

    assert result is False
    database_session.rollback.assert_called_once_with()
