"""Week 10 retry version-integrity tests."""

from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

from app.services.checkpoint_service import prepare_job_retry

JOB_ID = UUID(
    "11111111-1111-1111-1111-111111111111"
)

ORIGINAL_SCHEMA_VERSION = UUID(
    "22222222-2222-2222-2222-222222222222"
)


def test_retry_preserves_original_schema_configuration_version():
    job = SimpleNamespace(
        job_id=str(JOB_ID),
        status="failed",
        retry_count=0,
        completed_at=object(),
        error_message="simulated failure",
        schema_configuration_version_id=(
            str(ORIGINAL_SCHEMA_VERSION)
        ),
    )

    database_session = Mock()
    database_session.get.return_value = job

    retried_job = prepare_job_retry(
        database_session=database_session,
        job_id=str(JOB_ID),
    )

    assert retried_job is job
    assert retried_job.status == "queued"
    assert retried_job.retry_count == 1
    assert retried_job.completed_at is None
    assert retried_job.error_message is None

    assert (
        retried_job.schema_configuration_version_id
        == str(ORIGINAL_SCHEMA_VERSION)
    )


def test_multiple_retries_never_replace_schema_version():
    job = SimpleNamespace(
        job_id=str(JOB_ID),
        status="failed",
        retry_count=0,
        completed_at=object(),
        error_message="first failure",
        schema_configuration_version_id=(
            str(ORIGINAL_SCHEMA_VERSION)
        ),
    )

    database_session = Mock()
    database_session.get.return_value = job

    first_retry = prepare_job_retry(
        database_session=database_session,
        job_id=str(JOB_ID),
    )

    assert (
        first_retry.schema_configuration_version_id
        == str(ORIGINAL_SCHEMA_VERSION)
    )

    first_retry.status = "failed"
    first_retry.completed_at = object()
    first_retry.error_message = "second failure"

    second_retry = prepare_job_retry(
        database_session=database_session,
        job_id=str(JOB_ID),
    )

    assert second_retry.retry_count == 2
    assert (
        second_retry.schema_configuration_version_id
        == str(ORIGINAL_SCHEMA_VERSION)
    )
