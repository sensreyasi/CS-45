"""Tests for the Week 10 typed batch-writer contract."""

from dataclasses import FrozenInstanceError
from uuid import UUID

import pytest

from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
    TypedBatchStageResult,
    TypedBatchWriter,
)

JOB_ID = UUID("11111111-1111-1111-1111-111111111111")
SCHEMA_VERSION_ID = UUID(
    "22222222-2222-2222-2222-222222222222"
)
TARGET_PROFILE_VERSION_ID = UUID(
    "33333333-3333-3333-3333-333333333333"
)


class FakeTypedBatchWriter:
    """Minimal implementation used to verify the protocol."""

    def stage_batch(
        self,
        *,
        job_id: UUID,
        batch_number: int,
        schema_configuration_version_id: UUID,
        target_profile_version_id: UUID,
        accepted_records,
        rejected_records,
    ) -> TypedBatchStageResult:
        return TypedBatchStageResult(
            staged_typed_records=len(
                accepted_records
            ),
            staged_rejected_records=len(
                rejected_records
            ),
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
def test_typed_source_record_number_must_be_positive(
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
def test_typed_source_line_must_be_positive_or_none(
    source_line,
):
    with pytest.raises(
        ValueError,
        match="positive integer",
    ):
        TypedBatchRecord(
            source_record_number=1,
            source_line=source_line,
            values={"sample_id": "S-001"},
        )


def test_typed_values_must_be_mapping():
    with pytest.raises(
        TypeError,
        match="values must be a mapping",
    ):
        TypedBatchRecord(
            source_record_number=1,
            source_line=1,
            values=["not", "a", "mapping"],
        )


def test_rejected_batch_record_accepts_errors():
    record = RejectedBatchRecord(
        source_record_number=2,
        source_line=3,
        record_data={"sample_id": "bad"},
        errors=[
            {
                "reason_code": "INVALID_VALUE",
                "message": "Invalid sample",
            }
        ],
    )

    assert record.source_record_number == 2
    assert len(record.errors) == 1


def test_rejected_record_requires_errors():
    with pytest.raises(
        ValueError,
        match="at least one validation error",
    ):
        RejectedBatchRecord(
            source_record_number=2,
            source_line=3,
            record_data={"sample_id": "bad"},
            errors=[],
        )


def test_rejected_record_data_must_be_mapping():
    with pytest.raises(
        TypeError,
        match="record_data must be a mapping",
    ):
        RejectedBatchRecord(
            source_record_number=2,
            source_line=3,
            record_data=["bad"],
            errors=[
                {
                    "reason_code": "INVALID_VALUE"
                }
            ],
        )


def test_each_rejection_error_must_be_mapping():
    with pytest.raises(
        TypeError,
        match="each validation error",
    ):
        RejectedBatchRecord(
            source_record_number=2,
            source_line=3,
            record_data={"sample_id": "bad"},
            errors=["invalid"],
        )


def test_stage_result_reports_typed_and_rejected_counts():
    result = TypedBatchStageResult(
        staged_typed_records=3,
        staged_rejected_records=2,
    )

    assert result.staged_typed_records == 3
    assert result.staged_rejected_records == 2
    assert result.staged_records == 5


@pytest.mark.parametrize(
    (
        "typed_count",
        "rejected_count",
    ),
    [
        (-1, 0),
        (0, -1),
        (True, 0),
        (0, True),
    ],
)
def test_stage_result_rejects_invalid_counts(
    typed_count,
    rejected_count,
):
    with pytest.raises(
        ValueError,
        match="non-negative integer",
    ):
        TypedBatchStageResult(
            staged_typed_records=typed_count,
            staged_rejected_records=rejected_count,
        )


def test_writer_protocol_accepts_full_batch_contract():
    writer = FakeTypedBatchWriter()

    assert isinstance(
        writer,
        TypedBatchWriter,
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
        accepted_records=[
            TypedBatchRecord(
                source_record_number=1,
                source_line=1,
                values={"sample_id": "S-001"},
            )
        ],
        rejected_records=[
            RejectedBatchRecord(
                source_record_number=2,
                source_line=2,
                record_data={"sample_id": "bad"},
                errors=[
                    {
                        "reason_code": "INVALID_VALUE",
                        "message": "Invalid sample",
                    }
                ],
            )
        ],
    )

    assert result.staged_typed_records == 1
    assert result.staged_rejected_records == 1
    assert result.staged_records == 2
