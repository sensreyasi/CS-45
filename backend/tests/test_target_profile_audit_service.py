from unittest.mock import Mock, patch
from uuid import uuid4

from app.services.target_profile_audit_service import (
    TARGET_PROFILE_CREATED,
    TARGET_PROFILE_SELECTED,
    emit_target_profile_audit_event,
)


def test_target_profile_audit_emits_safe_lifecycle_context():
    database_session = Mock()
    profile_id = uuid4()
    version_id = uuid4()
    job_id = str(uuid4())

    with patch(
        "app.services.target_profile_audit_service.record_audit_event"
    ) as record_event:
        result = emit_target_profile_audit_event(
            database_session=database_session,
            action=TARGET_PROFILE_SELECTED,
            actor="week10-admin",
            target_profile_id=profile_id,
            target_profile_version_id=version_id,
            job_id=job_id,
            event_details={
                "source_format": "csv",
            },
        )

    assert result is True

    record_event.assert_called_once_with(
        database_session=database_session,
        actor="week10-admin",
        action=TARGET_PROFILE_SELECTED,
        job_id=job_id,
        event_details={
            "source_format": "csv",
            "target_profile_id": str(profile_id),
            "target_profile_version_id": str(version_id),
        },
    )

    database_session.rollback.assert_not_called()


def test_target_profile_audit_failure_returns_false_and_rolls_back():
    database_session = Mock()

    with patch(
        "app.services.target_profile_audit_service.record_audit_event",
        side_effect=RuntimeError("private database detail"),
    ):
        result = emit_target_profile_audit_event(
            database_session=database_session,
            action=TARGET_PROFILE_CREATED,
            actor="week10-admin",
            target_profile_id=uuid4(),
        )

    assert result is False
    database_session.rollback.assert_called_once()


def test_target_profile_audit_invalid_identifier_is_rejected():
    database_session = Mock()

    with patch(
        "app.services.target_profile_audit_service.record_audit_event"
    ) as record_event:
        result = emit_target_profile_audit_event(
            database_session=database_session,
            action=TARGET_PROFILE_CREATED,
            actor="week10-admin",
            target_profile_id="not-a-uuid",
        )

    assert result is False
    record_event.assert_not_called()
    database_session.rollback.assert_called_once()


def test_target_profile_audit_defaults_missing_actor():
    database_session = Mock()

    with patch(
        "app.services.target_profile_audit_service.record_audit_event"
    ) as record_event:
        result = emit_target_profile_audit_event(
            database_session=database_session,
            action=TARGET_PROFILE_CREATED,
            actor=None,
        )

    assert result is True

    record_event.assert_called_once_with(
        database_session=database_session,
        actor="system",
        action=TARGET_PROFILE_CREATED,
        job_id=None,
        event_details={},
    )

def test_target_profile_audit_does_not_forward_source_records():
    database_session = Mock()

    with patch(
        "app.services.target_profile_audit_service.record_audit_event"
    ) as record_event:
        result = emit_target_profile_audit_event(
            database_session=database_session,
            action=TARGET_PROFILE_CREATED,
            actor="week10-admin",
            event_details={
                "profile_name": "sample-observation",
                "source_record": {
                    "email": "person@example.com",
                    "medical_data": "sensitive-value",
                },
                "source_records": [
                    {"customer_name": "Example Customer"}
                ],
            },
        )

    assert result is True

    recorded_details = record_event.call_args.kwargs[
        "event_details"
    ]

    assert recorded_details == {
        "profile_name": "sample-observation",
    }