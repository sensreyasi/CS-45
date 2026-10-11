"""Tests for the Week 10 typed batch-writer contract."""

from dataclasses import FrozenInstanceError
from uuid import UUID

import pytest

from app.services.typed_batch_writer_contract import (
    TypedBatchRecord,
    TypedBatchStageResult,
    TypedBatchWriter,
)

JOB_ID = UUID("11111111-1111-1111-1111-111111111111")
TARGET_PROFILE_VERSION_ID = UUID(
    "22222222-2222-2222-2222-222222222222"
)


class FakeTypedBatchWriter:
    """Minimal implementation used to verify the protocol."""

    def stage_batch(
        self,
        *,
        job_id: UUID,
        batch_number: int,
        target_profile_version_id: UUID,
        records,
    ) -> TypedBatchStageResult:
        return TypedBatchStageResult(
            staged_records=len(records)
        )


def test_typed_batch_record_accepts_typed_values():
    record = TypedBatchRecord(
        source_record_number=1,
        source_line=2,
        values={
            "sample_id": "S-001",
            "subject_age": 21,
            "active": True,
        },
    )

    assert record.source_record_number == 1
    assert record.source_line == 2
    assert record.values["subject_age"] == 21


def test_typed_batch_record_is_immutable():
    record = TypedBatchRecord(
        source_record_number=1,
        source_line=1,
        values={"sample_id": "S-001"},
    )

    with pytest.raises(FrozenInstanceError):
        record.source_record_number = 2


@pytest.mark.parametrize(
    "source_record_number",
    [0, -1, True],
)
def test_source_record_number_must_be_positive_integer(
    source_record_number,
):
    with pytest.raises(
        ValueError,
        match="positive integer",
    ):
        TypedBatchRecord(
            source_record_number=source_record_number,
            source_line=1,
            values={"sample_id": "S-001"},
        )


@pytest.mark.parametrize(
    "source_line",
    [0, -1, True],
)
def test_source_line_must_be_positive_integer_or_none(
    source_line,
):
    with pytest.raises(
        ValueError,
        match="positive integer or None",
    ):
        TypedBatchRecord(
            source_record_number=1,
            source_line=source_line,
            values={"sample_id": "S-001"},
        )


def test_values_must_be_mapping():
    with pytest.raises(
        TypeError,
        match="values must be a mapping",
    ):
        TypedBatchRecord(
            source_record_number=1,
            source_line=1,
            values=["not", "a", "mapping"],
        )


def test_stage_result_accepts_non_negative_count():
    result = TypedBatchStageResult(
        staged_records=2
    )

    assert result.staged_records == 2


@pytest.mark.parametrize(
    "staged_records",
    [-1, True],
)
def test_stage_result_rejects_invalid_count(
    staged_records,
):
    with pytest.raises(
        ValueError,
        match="non-negative integer",
    ):
        TypedBatchStageResult(
            staged_records=staged_records
        )


def test_writer_protocol_accepts_compatible_implementation():
    writer = FakeTypedBatchWriter()

    assert isinstance(
        writer,
        TypedBatchWriter,
    )

    result = writer.stage_batch(
        job_id=JOB_ID,
        batch_number=1,
        target_profile_version_id=(
            TARGET_PROFILE_VERSION_ID
        ),
        records=[
            TypedBatchRecord(
                source_record_number=1,
                source_line=1,
                values={"sample_id": "S-001"},
            )
        ],
    )

    assert result.staged_records == 1
