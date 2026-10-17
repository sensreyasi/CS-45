"""Week 10 partial-failure integrity tests."""

from uuid import UUID

import pytest

from app.services.typed_batch_transaction_service import (
    commit_typed_batch_transaction,
)
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)
from app.services.typed_batch_writer_service import (
    RepositoryTypedBatchWriter,
)

JOB_ID = UUID(
    "11111111-1111-1111-1111-111111111111"
)
SCHEMA_VERSION_ID = UUID(
    "22222222-2222-2222-2222-222222222222"
)
TARGET_PROFILE_VERSION_ID = UUID(
    "33333333-3333-3333-3333-333333333333"
)


class RecordingSession:
    def __init__(self, events):
        self.events = events

    def flush(self):
        self.events.append("flush")

    def commit(self):
        self.events.append("commit")

    def rollback(self):
        self.events.append("rollback")


class RejectFailureRepository:
    """Target staging succeeds, rejected staging then fails."""

    def __init__(self, events):
        self.events = events

    def stage_typed_records(
        self,
        *,
        job_id,
        batch_number,
        schema_configuration_version_id,
        target_profile_version_id,
        records,
    ):
        self.events.append("typed")
        return len(records)

    def stage_rejected_records(
        self,
        *,
        job_id,
        batch_number,
        schema_configuration_version_id,
        target_profile_version_id,
        records,
    ):
        self.events.append("rejected")
        raise RuntimeError("rejected staging failed")


class RecordingProgressStager:
    def __init__(self, events):
        self.events = events
        self.calls = []

    def stage_progress(
        self,
        *,
        job_id,
        progress,
    ):
        self.events.append("progress")
        self.calls.append(
            {
                "job_id": job_id,
                "progress": progress,
            }
        )


def test_rejected_failure_after_typed_stage_rolls_back_everything():
    events = []
    session = RecordingSession(events)
    progress_stager = RecordingProgressStager(
        events
    )

    repository = RejectFailureRepository(events)

    writer = RepositoryTypedBatchWriter(
        repository
    )

    accepted = [
        TypedBatchRecord(
            source_record_number=1,
            source_line=2,
            values={
                "sample_id": "S-001",
            },
        )
    ]

    rejected = [
        RejectedBatchRecord(
            source_record_number=2,
            source_line=3,
            record_data={
                "sample_id": "bad",
            },
            errors=[
                {
                    "reason_code": "INVALID_VALUE",
                    "message": "Invalid sample",
                }
            ],
        )
    ]

    with pytest.raises(
        RuntimeError,
        match="rejected staging failed",
    ):
        commit_typed_batch_transaction(
            database_session=session,
            typed_batch_writer=writer,
            progress_stager=progress_stager,
            job_id=JOB_ID,
            batch_number=1,
            schema_configuration_version_id=(
                SCHEMA_VERSION_ID
            ),
            target_profile_version_id=(
                TARGET_PROFILE_VERSION_ID
            ),
            last_record_index=2,
            last_source_line=3,
            accepted_records=accepted,
            rejected_records=rejected,
        )

    assert events == [
        "typed",
        "rejected",
        "rollback",
    ]

    assert progress_stager.calls == []

    assert "flush" not in events
    assert "commit" not in events
