"""Tests for Week 10 transactional typed batch persistence."""

from uuid import UUID

import pytest

from app.services.typed_batch_transaction_service import (
    BatchProgress,
    commit_typed_batch_transaction,
)
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
    TypedBatchStageResult,
)

JOB_ID = UUID("11111111-1111-1111-1111-111111111111")
SCHEMA_VERSION_ID = UUID(
    "22222222-2222-2222-2222-222222222222"
)
TARGET_PROFILE_VERSION_ID = UUID(
    "33333333-3333-3333-3333-333333333333"
)


class RecordingSession:
    """Minimal transaction fake with failure injection."""

    def __init__(
        self,
        events,
        *,
        fail_flush=False,
        fail_commit=False,
    ):
        self.events = events
        self.fail_flush = fail_flush
        self.fail_commit = fail_commit

    def flush(self):
        self.events.append("flush")

        if self.fail_flush:
            raise RuntimeError(
                "flush failed"
            )

    def commit(self):
        self.events.append("commit")

        if self.fail_commit:
            raise RuntimeError(
                "commit failed"
            )

    def rollback(self):
        self.events.append("rollback")


class RecordingWriter:
    """Typed writer fake used to observe transaction ordering."""

    def __init__(
        self,
        events,
        *,
        fail=False,
        typed_count=None,
        rejected_count=None,
    ):
        self.events = events
        self.fail = fail
        self.typed_count = typed_count
        self.rejected_count = (
            rejected_count
        )

    def stage_batch(
        self,
        *,
        job_id,
        batch_number,
        schema_configuration_version_id,
        target_profile_version_id,
        accepted_records,
        rejected_records,
    ):
        self.events.append("writer")

        if self.fail:
            raise RuntimeError(
                "typed staging failed"
            )

        typed_count = (
            len(accepted_records)
            if self.typed_count is None
            else self.typed_count
        )
        rejected_count = (
            len(rejected_records)
            if self.rejected_count is None
            else self.rejected_count
        )

        return TypedBatchStageResult(
            staged_typed_records=typed_count,
            staged_rejected_records=(
                rejected_count
            ),
        )


class RecordingProgressStager:
    """Progress fake used to prove checkpoint ordering."""

    def __init__(
        self,
        events,
        *,
        fail=False,
    ):
        self.events = events
        self.fail = fail
        self.calls = []

    def stage_progress(
        self,
        *,
        job_id,
        progress,
    ):
        self.events.append("progress")

        if self.fail:
            raise RuntimeError(
                "progress staging failed"
            )

        self.calls.append(
            {
                "job_id": job_id,
                "progress": progress,
            }
        )


def accepted_records():
    return [
        TypedBatchRecord(
            source_record_number=1,
            source_line=2,
            values={
                "sample_id": "S-001",
                "subject_age": 21,
            },
        ),
        TypedBatchRecord(
            source_record_number=2,
            source_line=3,
            values={
                "sample_id": "S-002",
                "subject_age": 25,
            },
        ),
    ]


def rejected_records():
    return [
        RejectedBatchRecord(
            source_record_number=3,
            source_line=4,
            record_data={
                "sample_id": "bad",
                "subject_age": "invalid",
            },
            errors=[
                {
                    "reason_code": "INVALID_TYPE",
                    "message": "Age must be an integer",
                }
            ],
        )
    ]


def run_transaction(
    *,
    session,
    writer,
    progress_stager,
):
    return commit_typed_batch_transaction(
        database_session=session,
        typed_batch_writer=writer,
        progress_stager=progress_stager,
        job_id=JOB_ID,
        batch_number=4,
        schema_configuration_version_id=(
            SCHEMA_VERSION_ID
        ),
        target_profile_version_id=(
            TARGET_PROFILE_VERSION_ID
        ),
        last_record_index=3,
        last_source_line=4,
        accepted_records=accepted_records(),
        rejected_records=rejected_records(),
    )


def test_successful_batch_commits_in_required_order():
    events = []
    session = RecordingSession(events)
    writer = RecordingWriter(events)
    progress_stager = (
        RecordingProgressStager(events)
    )

    result = run_transaction(
        session=session,
        writer=writer,
        progress_stager=progress_stager,
    )

    assert events == [
        "writer",
        "progress",
        "flush",
        "commit",
    ]

    assert result.staged_typed_records == 2
    assert result.staged_rejected_records == 1


def test_progress_contains_batch_counts_and_checkpoint_boundary():
    events = []
    progress_stager = (
        RecordingProgressStager(events)
    )

    run_transaction(
        session=RecordingSession(events),
        writer=RecordingWriter(events),
        progress_stager=progress_stager,
    )

    assert len(progress_stager.calls) == 1

    call = progress_stager.calls[0]

    assert call["job_id"] == JOB_ID
    assert call["progress"] == BatchProgress(
        batch_number=4,
        last_record_index=3,
        last_source_line=4,
        processed_records=3,
        accepted_records=2,
        rejected_records=1,
        typed_inserted_records=2,
    )


def test_writer_failure_rolls_back_without_checkpoint_progress():
    events = []
    progress_stager = (
        RecordingProgressStager(events)
    )

    with pytest.raises(
        RuntimeError,
        match="typed staging failed",
    ):
        run_transaction(
            session=RecordingSession(
                events
            ),
            writer=RecordingWriter(
                events,
                fail=True,
            ),
            progress_stager=(
                progress_stager
            ),
        )

    assert events == [
        "writer",
        "rollback",
    ]
    assert progress_stager.calls == []


def test_progress_failure_rolls_back_before_flush_or_commit():
    events = []

    with pytest.raises(
        RuntimeError,
        match="progress staging failed",
    ):
        run_transaction(
            session=RecordingSession(
                events
            ),
            writer=RecordingWriter(
                events
            ),
            progress_stager=(
                RecordingProgressStager(
                    events,
                    fail=True,
                )
            ),
        )

    assert events == [
        "writer",
        "progress",
        "rollback",
    ]


def test_flush_failure_rolls_back_without_commit():
    events = []

    with pytest.raises(
        RuntimeError,
        match="flush failed",
    ):
        run_transaction(
            session=RecordingSession(
                events,
                fail_flush=True,
            ),
            writer=RecordingWriter(
                events
            ),
            progress_stager=(
                RecordingProgressStager(
                    events
                )
            ),
        )

    assert events == [
        "writer",
        "progress",
        "flush",
        "rollback",
    ]


def test_commit_failure_triggers_rollback():
    events = []

    with pytest.raises(
        RuntimeError,
        match="commit failed",
    ):
        run_transaction(
            session=RecordingSession(
                events,
                fail_commit=True,
            ),
            writer=RecordingWriter(
                events
            ),
            progress_stager=(
                RecordingProgressStager(
                    events
                )
            ),
        )

    assert events == [
        "writer",
        "progress",
        "flush",
        "commit",
        "rollback",
    ]


def test_typed_count_mismatch_rolls_back_before_progress():
    events = []
    progress_stager = (
        RecordingProgressStager(events)
    )

    with pytest.raises(
        ValueError,
        match=(
            "Typed inserted count does not "
            "match accepted records"
        ),
    ):
        run_transaction(
            session=RecordingSession(
                events
            ),
            writer=RecordingWriter(
                events,
                typed_count=1,
            ),
            progress_stager=(
                progress_stager
            ),
        )

    assert events == [
        "writer",
        "rollback",
    ]
    assert progress_stager.calls == []


def test_empty_batch_is_rejected_before_transaction_starts():
    events = []
    session = RecordingSession(events)
    writer = RecordingWriter(events)
    progress_stager = (
        RecordingProgressStager(events)
    )

    with pytest.raises(
        ValueError,
        match="at least one record",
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
            last_record_index=1,
            last_source_line=1,
            accepted_records=[],
            rejected_records=[],
        )

    assert events == []
    assert progress_stager.calls == []
