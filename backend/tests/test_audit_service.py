from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, or_, select

from app.database.connection import SessionLocal
from app.models.database_models import (
    AuditEvent,
    Dataset,
)
from app.services.audit_service import (
    get_audit_event,
    get_audit_event_page,
    record_audit_event,
)
from app.services.database_service import (
    create_dataset,
    create_file_asset,
    create_ingestion_job,
)


def create_test_job(database_session):
    """Create a dataset, file asset, and ingestion job."""

    content = (
        f"audit-service-test-{uuid4()}".encode("utf-8")
    )
    checksum = sha256(content).hexdigest()

    dataset = create_dataset(
        database_session=database_session,
        name=f"Audit Test {uuid4()}",
        description="Audit persistence test dataset",
    )

    file_asset = create_file_asset(
        database_session=database_session,
        dataset_id=dataset.id,
        original_filename="audit-test.json",
        stored_filename=(
            f"temporary/audit-test-{uuid4()}.json"
        ),
        file_size=len(content),
        checksum_sha256=checksum,
    )

    job_id = str(uuid4())

    create_ingestion_job(
        database_session=database_session,
        job_id=job_id,
        file_id=file_asset.id,
    )

    return dataset.id, job_id


def remove_test_data(
    database_session,
    dataset_id: int | None,
    job_id: str | None,
) -> None:
    """Delete test audit events and their test dataset."""

    database_session.rollback()

    if job_id is not None:
        database_session.execute(
            delete(AuditEvent).where(
                or_(
                    AuditEvent.job_id == job_id,
                    AuditEvent.event_details[
                        "target_job_id"
                    ].astext
                    == job_id,
                )
            )
        )

    if dataset_id is not None:
        database_session.execute(
            delete(Dataset).where(
                Dataset.id == dataset_id
            )
        )

    database_session.commit()


def count_job_audit_events(
    database_session,
    job_id: str,
) -> int:
    """Count audit events using both live and retained IDs."""

    count = database_session.scalar(
        select(func.count(AuditEvent.id)).where(
            or_(
                AuditEvent.job_id == job_id,
                AuditEvent.event_details[
                    "target_job_id"
                ].astext
                == job_id,
            )
        )
    )

    return int(count or 0)


def test_record_and_retrieve_job_audit_event():
    database_session = SessionLocal()
    dataset_id = None
    job_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        audit_event = record_audit_event(
            database_session=database_session,
            job_id=job_id,
            actor="test-admin",
            action="INGESTION_STARTED",
            event_details={
                "source_format": "ndjson",
                "batch_size": 1000,
            },
        )

        assert audit_event.id is not None
        assert str(audit_event.job_id) == job_id
        assert audit_event.actor == "test-admin"
        assert audit_event.action == "INGESTION_STARTED"
        assert audit_event.event_details[
            "source_format"
        ] == "ndjson"
        assert audit_event.event_details[
            "batch_size"
        ] == 1000
        assert audit_event.event_details[
            "target_job_id"
        ] == job_id
        assert audit_event.created_at is not None

        retrieved_event = get_audit_event(
            database_session=database_session,
            audit_event_id=audit_event.id,
        )

        assert retrieved_event is not None
        assert retrieved_event.id == audit_event.id

        events, total = get_audit_event_page(
            database_session=database_session,
            job_id=job_id,
            actor="test-admin",
            action="INGESTION_STARTED",
        )

        assert total == 1
        assert len(events) == 1
        assert events[0].id == audit_event.id

    finally:
        remove_test_data(
            database_session=database_session,
            dataset_id=dataset_id,
            job_id=job_id,
        )
        database_session.close()


def test_audit_event_filtering_and_pagination():
    database_session = SessionLocal()
    dataset_id = None
    job_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        actor = f"pagination-user-{uuid4()}"

        actions = [
            "JOB_RECEIVED",
            "JOB_STARTED",
            "JOB_CHECKPOINTED",
            "JOB_COMPLETED",
        ]

        created_events = []

        for sequence, action in enumerate(
            actions,
            start=1,
        ):
            created_events.append(
                record_audit_event(
                    database_session=database_session,
                    job_id=job_id,
                    actor=actor,
                    action=action,
                    event_details={
                        "sequence": sequence,
                    },
                )
            )

        page, total = get_audit_event_page(
            database_session=database_session,
            job_id=job_id,
            actor=actor,
            limit=2,
            offset=1,
        )

        assert total == 4
        assert [event.id for event in page] == [
            created_events[2].id,
            created_events[1].id,
        ]

        completed_events, completed_total = (
            get_audit_event_page(
                database_session=database_session,
                job_id=job_id,
                actor=actor,
                action="JOB_COMPLETED",
            )
        )

        assert completed_total == 1
        assert len(completed_events) == 1
        assert (
            completed_events[0].id
            == created_events[3].id
        )

    finally:
        remove_test_data(
            database_session=database_session,
            dataset_id=dataset_id,
            job_id=job_id,
        )
        database_session.close()


def test_audit_input_validation():
    database_session = SessionLocal()
    dataset_id = None
    job_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        with pytest.raises(
            ValueError,
            match="actor cannot be empty",
        ):
            record_audit_event(
                database_session=database_session,
                actor=" ",
                action="JOB_STARTED",
                job_id=job_id,
            )

        with pytest.raises(
            ValueError,
            match="action cannot be empty",
        ):
            record_audit_event(
                database_session=database_session,
                actor="test-admin",
                action=" ",
                job_id=job_id,
            )

        with pytest.raises(
            ValueError,
            match="event_details must be a dictionary",
        ):
            record_audit_event(
                database_session=database_session,
                actor="test-admin",
                action="JOB_STARTED",
                job_id=job_id,
                event_details=["not", "a", "dictionary"],
            )

        with pytest.raises(
            ValueError,
            match=(
                "event_details must contain "
                "JSON-compatible values"
            ),
        ):
            record_audit_event(
                database_session=database_session,
                actor="test-admin",
                action="JOB_STARTED",
                job_id=job_id,
                event_details={
                    "invalid_value": {1, 2, 3},
                },
            )

        with pytest.raises(
            ValueError,
            match="job_id must be a valid UUID",
        ):
            record_audit_event(
                database_session=database_session,
                actor="test-admin",
                action="JOB_STARTED",
                job_id="not-a-uuid",
            )

        missing_job_id = str(uuid4())

        with pytest.raises(
            ValueError,
            match=(
                f"Ingestion job {missing_job_id} "
                "does not exist"
            ),
        ):
            record_audit_event(
                database_session=database_session,
                actor="test-admin",
                action="JOB_STARTED",
                job_id=missing_job_id,
            )

        with pytest.raises(
            ValueError,
            match=(
                "event_details.target_job_id does not "
                "match job_id"
            ),
        ):
            record_audit_event(
                database_session=database_session,
                actor="test-admin",
                action="JOB_STARTED",
                job_id=job_id,
                event_details={
                    "target_job_id": str(uuid4()),
                },
            )

        with pytest.raises(
            ValueError,
            match=(
                "audit_event_id must be a "
                "positive integer"
            ),
        ):
            get_audit_event(
                database_session=database_session,
                audit_event_id=0,
            )

        assert count_job_audit_events(
            database_session,
            job_id,
        ) == 0

    finally:
        remove_test_data(
            database_session=database_session,
            dataset_id=dataset_id,
            job_id=job_id,
        )
        database_session.close()


def test_audit_event_survives_job_deletion():
    database_session = SessionLocal()
    dataset_id = None
    job_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        audit_event = record_audit_event(
            database_session=database_session,
            actor="test-admin",
            action="INGESTION_DELETED",
            job_id=job_id,
            event_details={
                "reason": "Test cascade deletion",
            },
        )

        audit_event_id = audit_event.id

        database_session.execute(
            delete(Dataset).where(
                Dataset.id == dataset_id
            )
        )
        database_session.commit()

        dataset_id = None
        database_session.expire_all()

        preserved_event = get_audit_event(
            database_session=database_session,
            audit_event_id=audit_event_id,
        )

        assert preserved_event is not None
        assert preserved_event.job_id is None
        assert preserved_event.event_details[
            "target_job_id"
        ] == job_id

        events, total = get_audit_event_page(
            database_session=database_session,
            job_id=job_id,
        )

        assert total == 1
        assert len(events) == 1
        assert events[0].id == audit_event_id

    finally:
        remove_test_data(
            database_session=database_session,
            dataset_id=dataset_id,
            job_id=job_id,
        )
        database_session.close()


def test_record_audit_event_without_job():
    database_session = SessionLocal()
    audit_event_id = None

    try:
        actor = f"system-worker-{uuid4()}"

        audit_event = record_audit_event(
            database_session=database_session,
            actor=actor,
            action="WORKER_STARTED",
            event_details={
                "worker": "celery-test-worker",
            },
        )

        audit_event_id = audit_event.id

        assert audit_event.job_id is None
        assert (
            "target_job_id"
            not in audit_event.event_details
        )

        events, total = get_audit_event_page(
            database_session=database_session,
            actor=actor,
        )

        assert total == 1
        assert len(events) == 1
        assert events[0].id == audit_event_id

    finally:
        database_session.rollback()

        if audit_event_id is not None:
            database_session.execute(
                delete(AuditEvent).where(
                    AuditEvent.id == audit_event_id
                )
            )
            database_session.commit()

        database_session.close()


def test_audit_pagination_validation():
    database_session = SessionLocal()

    try:
        with pytest.raises(
            ValueError,
            match="limit must be between 1 and 200",
        ):
            get_audit_event_page(
                database_session=database_session,
                limit=0,
            )

        with pytest.raises(
            ValueError,
            match=(
                "offset must be a non-negative integer"
            ),
        ):
            get_audit_event_page(
                database_session=database_session,
                offset=-1,
            )

    finally:
        database_session.close()

def test_audit_event_removes_sensitive_details():
    database_session = SessionLocal()
    audit_event_id = None

    try:
        audit_event = record_audit_event(
            database_session=database_session,
            actor="test-admin",
            action="SECURITY_TEST",
            event_details={
                "description": "safe value",
                "password": "super-secret",
                "token": "secret-token",
                "authorization": "Bearer secret-token",
                "api_key": "secret-api-key",
                "nested": {
                    "secret": "nested-secret",
                    "visible": "keep this",
                },
            },
        )

        audit_event_id = audit_event.id

        assert audit_event.event_details == {
            "description": "safe value",
            "nested": {
                "visible": "keep this",
            },
        }

    finally:
        if audit_event_id is not None:
            database_session.query(AuditEvent).filter(
                AuditEvent.id == audit_event_id
            ).delete()
            database_session.commit()

        database_session.close()
