"""Tests for Week 10 typed-record duplicate protection."""

from uuid import UUID

from app.services.typed_batch_writer_contract import (
    TypedBatchRecord,
)
from app.services.typed_persistence_duplicate_guard import (
    select_idempotent_typed_records,
)
from app.services.typed_persistence_idempotency import (
    build_typed_record_idempotency_key,
)

JOB_ID = UUID(
    "11111111-1111-1111-1111-111111111111"
)
OTHER_JOB_ID = UUID(
    "11111111-1111-1111-1111-111111111112"
)
SCHEMA_A = UUID(
    "22222222-2222-2222-2222-222222222222"
)
SCHEMA_B = UUID(
    "22222222-2222-2222-2222-222222222223"
)
TARGET_A = UUID(
    "33333333-3333-3333-3333-333333333333"
)
TARGET_B = UUID(
    "33333333-3333-3333-3333-333333333334"
)


def make_record(
    number: int = 1,
) -> TypedBatchRecord:
    return TypedBatchRecord(
        source_record_number=number,
        source_line=number + 1,
        values={
            "sample_id": f"S-{number:03d}",
        },
    )


def existing_key(
    record: TypedBatchRecord,
    *,
    job_id=JOB_ID,
    schema_version=SCHEMA_A,
    target_version=TARGET_A,
):
    return build_typed_record_idempotency_key(
        job_id=job_id,
        source_record_number=(
            record.source_record_number
        ),
        schema_configuration_version_id=(
            schema_version
        ),
        target_profile_version_id=target_version,
    )


def select(
    records,
    *,
    job_id=JOB_ID,
    schema_version=SCHEMA_A,
    target_version=TARGET_A,
    existing_keys=(),
):
    return select_idempotent_typed_records(
        job_id=job_id,
        schema_configuration_version_id=(
            schema_version
        ),
        target_profile_version_id=target_version,
        records=records,
        existing_keys=existing_keys,
    )


def test_duplicate_inside_same_batch_is_not_inserted_twice():
    record = make_record()

    result = select([record, record])

    assert result.records_to_insert == (record,)
    assert result.insert_count == 1
    assert result.duplicate_count == 1


def test_retry_of_persisted_record_is_skipped():
    record = make_record()

    result = select(
        [record],
        existing_keys={existing_key(record)},
    )

    assert result.records_to_insert == ()
    assert result.insert_count == 0
    assert result.duplicate_count == 1


def test_new_records_preserve_source_order():
    first = make_record(1)
    second = make_record(2)
    third = make_record(3)

    result = select(
        [first, second, third],
        existing_keys={existing_key(second)},
    )

    assert result.records_to_insert == (
        first,
        third,
    )
    assert result.duplicate_count == 1


def test_different_schema_version_is_independent():
    record = make_record()

    result = select(
        [record],
        schema_version=SCHEMA_B,
        existing_keys={
            existing_key(
                record,
                schema_version=SCHEMA_A,
            )
        },
    )

    assert result.records_to_insert == (record,)
    assert result.duplicate_count == 0


def test_different_target_profile_version_is_independent():
    record = make_record()

    result = select(
        [record],
        target_version=TARGET_B,
        existing_keys={
            existing_key(
                record,
                target_version=TARGET_A,
            )
        },
    )

    assert result.records_to_insert == (record,)
    assert result.duplicate_count == 0


def test_different_job_is_independent():
    record = make_record()

    result = select(
        [record],
        job_id=OTHER_JOB_ID,
        existing_keys={existing_key(record)},
    )

    assert result.records_to_insert == (record,)
    assert result.duplicate_count == 0


def test_empty_batch_returns_empty_selection():
    result = select([])

    assert result.records_to_insert == ()
    assert result.duplicate_keys == ()
    assert result.insert_count == 0
    assert result.duplicate_count == 0


def test_same_source_record_with_two_configurations_stays_separate():
    record = make_record(1)

    first_configuration = select(
        [record],
        job_id=JOB_ID,
        schema_version=SCHEMA_A,
        target_version=TARGET_A,
    )

    first_key = existing_key(
        record,
        job_id=JOB_ID,
        schema_version=SCHEMA_A,
        target_version=TARGET_A,
    )

    second_configuration = select(
        [record],
        job_id=OTHER_JOB_ID,
        schema_version=SCHEMA_B,
        target_version=TARGET_B,
        existing_keys={first_key},
    )

    assert first_configuration.records_to_insert == (
        record,
    )

    assert second_configuration.records_to_insert == (
        record,
    )

    second_key = existing_key(
        record,
        job_id=OTHER_JOB_ID,
        schema_version=SCHEMA_B,
        target_version=TARGET_B,
    )

    assert first_key != second_key
    assert first_configuration.duplicate_count == 0
    assert second_configuration.duplicate_count == 0
