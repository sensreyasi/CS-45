"""Week 8 regression tests for the internal ingestion-worker boundary."""

import inspect

from app.services.file_processor import process_file
from app.tasks.ingestion_tasks import _run_ingestion_job


FORBIDDEN_AUTH_PARAMETERS = {
    "token",
    "bearer_token",
    "jwt",
    "principal",
    "authorization",
    "user_token",
}


def test_internal_worker_requires_only_job_id():
    """The worker must process an assigned job without an end-user token."""

    parameters = inspect.signature(
        _run_ingestion_job
    ).parameters

    assert list(parameters) == ["job_id"]


def test_record_processor_has_no_end_user_authorization_parameters():
    """Authorization must remain outside the per-record processing loop."""

    parameters = set(
        inspect.signature(
            process_file
        ).parameters
    )

    assert FORBIDDEN_AUTH_PARAMETERS.isdisjoint(
        parameters
    )
