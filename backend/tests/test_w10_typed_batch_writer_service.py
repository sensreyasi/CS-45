"""Tests for Week 10 batched typed-target persistence."""

from uuid import UUID

import pytest

from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)
from app.services.typed_batch_writer_service import (
    RepositoryTypedBatchWriter,
    TypedBatchInsertError,
)

JOB_ID = UUID("11111111-1111-1111-1111-111111111111")
SCHEMA_VERSION_ID = UUID(
    "22222222-2222-2222-2222-222222222222"
)
TARGET_PROFILE_VERSION_ID = UUID(
    "33333333-3333-3333-3333-333333333333"
)


class RecordingRepository:
    """Repository fake that records each bounded batch call."""

    def __init__(
        self,
        *,
        typed_count: int | None = None,
        rejected_count: int | None = None,
    ) -> None:
        self.typed_count = typed_count
        self.rejected_count = rejected_count
        self.typed_calls = []
        self.rejected_calls = []

    def stage_typed_records(
        self,
        *,
        job_id,
        batch_number,
        schema_configuration_version_id,
        target_profile_version_id,
        records,
    ) -> int:
        self.typed_calls.append(
            {
                "job_id": job_id,
                "batch_number": batch_number,
                "schema_configuration_version_id": (
                    schema_configuration_version_id
                ),
                "target_profile_version_id": (
                    target_profile_version_id
                ),
                "records": records,
            }
        )

        if self.typed_count is not None:
            return self.typed_count

        return len(records)

    def stage_rejected_records(
        self,
        *,
        job_id,
        batch_number,
        schema_configuration_version_id,
        target_profile_version_id,
        records,
    ) -> int:
        self.rejected_calls.append(
            {
                "job_id": job_id,
                "batch_number": batch_number,
                "schema_configuration_version_id": (
                    schema_configuration_version_id
                ),
                "target_profile_version_id": (
                    target_profile_version_id
                ),
                "records": records,
            }
        )

        if self.rejected_count is not None:
            return self.rejected_count

        return len(records)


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


def test_stage_batch_forwards_lineage_and_separates_records():
    repository = RecordingRepository()
    writer = RepositoryTypedBatchWriter(
        repository
    )
    accepted = accepted_records()
    rejected = rejected_records()

    result = writer.stage_batch(
        job_id=JOB_ID,
        batch_number=7,
        schema_configuration_version_id=(
            SCHEMA_VERSION_ID
        ),
        target_profile_version_id=(
            TARGET_PROFILE_VERSION_ID
        ),
        accepted_records=accepted,
        rejected_records=rejected,
    )

    assert result.staged_typed_records == 2
    assert result.staged_rejected_records == 1
    assert result.staged_records == 3

    assert len(repository.typed_calls) == 1
    assert len(repository.rejected_calls) == 1

    typed_call = repository.typed_calls[0]
    rejected_call = repository.rejected_calls[0]

    for call in (
        typed_call,
        rejected_call,
    ):
        assert call["job_id"] == JOB_ID
        assert call["batch_number"] == 7
        assert (
            call[
                "schema_configuration_version_id"
            ]
            == SCHEMA_VERSION_ID
        )
        assert (
            call["target_profile_version_id"]
            == TARGET_PROFILE_VERSION_ID
        )

    assert typed_call["records"] is accepted
    assert rejected_call["records"] is rejected


def test_accepted_only_batch_skips_rejected_insert():
    repository = RecordingRepository()
    writer = RepositoryTypedBatchWriter(
        repository
    )

    result = writer.stage_batch(
        job_id=JOB_ID,
        batch_number=1,
        schema_configuration_version_id=(
            SCHEMA_VERSION_ID
        ),
        target_profile_version_id=(
            TARGET_PROFILE_VERSION_ID
        ),
        accepted_records=accepted_records(),
        rejected_records=[],
    )

    assert result.staged_typed_records == 2
    assert result.staged_rejected_records == 0
    assert len(repository.typed_calls) == 1
    assert repository.rejected_calls == []


def test_rejected_only_batch_skips_typed_insert():
    repository = RecordingRepository()
    writer = RepositoryTypedBatchWriter(
        repository
    )

    result = writer.stage_batch(
        job_id=JOB_ID,
        batch_number=1,
        schema_configuration_version_id=(
            SCHEMA_VERSION_ID
        ),
        target_profile_version_id=(
            TARGET_PROFILE_VERSION_ID
        ),
        accepted_records=[],
        rejected_records=rejected_records(),
    )

    assert result.staged_typed_records == 0
    assert result.staged_rejected_records == 1
    assert repository.typed_calls == []
    assert len(repository.rejected_calls) == 1


def test_empty_batch_is_rejected():
    repository = RecordingRepository()
    writer = RepositoryTypedBatchWriter(
        repository
    )

    with pytest.raises(
        ValueError,
        match="at least one record",
    ):
        writer.stage_batch(
            job_id=JOB_ID,
            batch_number=1,
            schema_configuration_version_id=(
                SCHEMA_VERSION_ID
            ),
            target_profile_version_id=(
                TARGET_PROFILE_VERSION_ID
            ),
            accepted_records=[],
            rejected_records=[],
        )

    assert repository.typed_calls == []
    assert repository.rejected_calls == []


@pytest.mark.parametrize(
    "batch_number",
    [0, -1, True],
)
def test_batch_number_must_be_positive_integer(
    batch_number,
):
    repository = RecordingRepository()
    writer = RepositoryTypedBatchWriter(
        repository
    )

    with pytest.raises(
        ValueError,
        match="positive integer",
    ):
        writer.stage_batch(
            job_id=JOB_ID,
            batch_number=batch_number,
            schema_configuration_version_id=(
                SCHEMA_VERSION_ID
            ),
            target_profile_version_id=(
                TARGET_PROFILE_VERSION_ID
            ),
            accepted_records=accepted_records(),
            rejected_records=[],
        )


def test_typed_insert_count_must_match_batch():
    repository = RecordingRepository(
        typed_count=1
    )
    writer = RepositoryTypedBatchWriter(
        repository
    )

    with pytest.raises(
        TypedBatchInsertError,
        match="typed records staged count",
    ):
        writer.stage_batch(
            job_id=JOB_ID,
            batch_number=1,
            schema_configuration_version_id=(
                SCHEMA_VERSION_ID
            ),
            target_profile_version_id=(
                TARGET_PROFILE_VERSION_ID
            ),
            accepted_records=accepted_records(),
            rejected_records=[],
        )


def test_rejected_insert_count_must_match_batch():
    repository = RecordingRepository(
        rejected_count=0
    )
    writer = RepositoryTypedBatchWriter(
        repository
    )

    with pytest.raises(
        TypedBatchInsertError,
        match="rejected records staged count",
    ):
        writer.stage_batch(
            job_id=JOB_ID,
            batch_number=1,
            schema_configuration_version_id=(
                SCHEMA_VERSION_ID
            ),
            target_profile_version_id=(
                TARGET_PROFILE_VERSION_ID
            ),
            accepted_records=[],
            rejected_records=rejected_records(),
        )


@pytest.mark.parametrize(
    "invalid_count",
    [-1, True],
)
def test_invalid_repository_count_is_rejected(
    invalid_count,
):
    repository = RecordingRepository(
        typed_count=invalid_count
    )
    writer = RepositoryTypedBatchWriter(
        repository
    )

    with pytest.raises(
        TypedBatchInsertError,
        match="invalid staged count",
    ):
        writer.stage_batch(
            job_id=JOB_ID,
            batch_number=1,
            schema_configuration_version_id=(
                SCHEMA_VERSION_ID
            ),
            target_profile_version_id=(
                TARGET_PROFILE_VERSION_ID
            ),
            accepted_records=accepted_records(),
            rejected_records=[],
        )
