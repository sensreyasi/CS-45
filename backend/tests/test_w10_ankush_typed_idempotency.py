"""Tests for Week 10 typed-record idempotency."""

from uuid import UUID

import pytest

from app.services.typed_persistence_idempotency import (
    build_typed_record_idempotency_key,
)

JOB_ID = UUID(
    "11111111-1111-1111-1111-111111111111"
)
OTHER_JOB_ID = UUID(
    "11111111-1111-1111-1111-111111111112"
)
SCHEMA_VERSION_A = UUID(
    "22222222-2222-2222-2222-222222222222"
)
SCHEMA_VERSION_B = UUID(
    "22222222-2222-2222-2222-222222222223"
)
TARGET_VERSION_A = UUID(
    "33333333-3333-3333-3333-333333333333"
)
TARGET_VERSION_B = UUID(
    "33333333-3333-3333-3333-333333333334"
)


def build_key(
    *,
    job_id=JOB_ID,
    source_record_number=1,
    schema_version=SCHEMA_VERSION_A,
    target_version=TARGET_VERSION_A,
):
    return build_typed_record_idempotency_key(
        job_id=job_id,
        source_record_number=source_record_number,
        schema_configuration_version_id=(
            schema_version
        ),
        target_profile_version_id=target_version,
    )


def test_retry_of_same_record_has_same_identity():
    first_attempt = build_key()
    retry_attempt = build_key()

    assert first_attempt == retry_attempt
    assert hash(first_attempt) == hash(
        retry_attempt
    )


def test_different_source_record_has_new_identity():
    assert build_key(
        source_record_number=1
    ) != build_key(
        source_record_number=2
    )


def test_different_schema_version_has_new_identity():
    assert build_key(
        schema_version=SCHEMA_VERSION_A
    ) != build_key(
        schema_version=SCHEMA_VERSION_B
    )


def test_different_target_profile_version_has_new_identity():
    assert build_key(
        target_version=TARGET_VERSION_A
    ) != build_key(
        target_version=TARGET_VERSION_B
    )


def test_different_job_has_new_identity():
    assert build_key(
        job_id=JOB_ID
    ) != build_key(
        job_id=OTHER_JOB_ID
    )


def test_uuid_strings_normalise_to_same_identity():
    uuid_key = build_key()

    string_key = build_key(
        job_id=str(JOB_ID),
        schema_version=str(SCHEMA_VERSION_A),
        target_version=str(TARGET_VERSION_A),
    )

    assert uuid_key == string_key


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
        build_key(
            source_record_number=(
                source_record_number
            )
        )


def test_concurrent_attempts_build_same_record_identity():
    from concurrent.futures import ThreadPoolExecutor

    def build_same_key(_):
        return build_key(
            job_id=JOB_ID,
            source_record_number=1,
            schema_version=SCHEMA_VERSION_A,
            target_version=TARGET_VERSION_A,
        )

    with ThreadPoolExecutor(max_workers=8) as executor:
        keys = list(
            executor.map(
                build_same_key,
                range(100),
            )
        )

    assert len(keys) == 100
    assert len(set(keys)) == 1
    assert keys[0] == build_key()
