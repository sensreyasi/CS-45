from types import SimpleNamespace

import pytest

from app.models.database_models import (
    IngestionJob,
    IngestionSubmissionFile,
)
from app.services.ingestion_submission_file_service import (
    IngestionSubmissionFileError,
    get_submission_file,
    link_submission_file_to_job,
    mark_submission_file_failure,
)


class FakeSession:
    def __init__(self, submission_file=None, job=None):
        self.submission_file = submission_file
        self.job = job
        self.commits = 0
        self.refreshed = []

    def get(self, model, key):
        if model is IngestionSubmissionFile:
            if (
                self.submission_file is not None
                and str(self.submission_file.id) == str(key)
            ):
                return self.submission_file
            return None

        if model is IngestionJob:
            if (
                self.job is not None
                and str(self.job.job_id) == str(key)
            ):
                return self.job
            return None

        return None

    def commit(self):
        self.commits += 1

    def refresh(self, item):
        self.refreshed.append(item)


def test_link_submission_file_to_job_sets_real_links():
    submission_file = SimpleNamespace(
        id="submission-file-123",
        file_asset_id=None,
        ingestion_job_id=None,
        intake_status="pending",
        error_code="OLD_ERROR",
    )

    job = SimpleNamespace(
        job_id="job-123",
        file_id=77,
    )

    session = FakeSession(
        submission_file=submission_file,
        job=job,
    )

    updated = link_submission_file_to_job(
        database_session=session,
        submission_file_id="submission-file-123",
        job_id="job-123",
        intake_status="queued",
    )

    assert updated is submission_file
    assert updated.file_asset_id == 77
    assert updated.ingestion_job_id == "job-123"
    assert updated.intake_status == "queued"
    assert updated.error_code is None

    assert session.commits == 1
    assert session.refreshed == [submission_file]


def test_submission_file_failure_clears_links():
    submission_file = SimpleNamespace(
        id="submission-file-denied",
        file_asset_id=77,
        ingestion_job_id="old-job",
        intake_status="queued",
        error_code=None,
    )

    session = FakeSession(
        submission_file=submission_file,
    )

    updated = mark_submission_file_failure(
        database_session=session,
        submission_file_id="submission-file-denied",
        intake_status="retrieval_failed",
        error_code="FILE_ACCESS_DENIED",
    )

    assert updated is submission_file
    assert updated.intake_status == "retrieval_failed"
    assert updated.error_code == "FILE_ACCESS_DENIED"
    assert updated.file_asset_id is None
    assert updated.ingestion_job_id is None

    assert session.commits == 1
    assert session.refreshed == [submission_file]


def test_submission_file_missing_raises_safe_error():
    session = FakeSession()

    with pytest.raises(
        IngestionSubmissionFileError,
        match="submission file was not found",
    ):
        get_submission_file(
            session,
            "missing-item",
        )


def test_missing_job_raises_safe_error():
    submission_file = SimpleNamespace(
        id="submission-file-123",
        file_asset_id=None,
        ingestion_job_id=None,
        intake_status="pending",
        error_code=None,
    )

    session = FakeSession(
        submission_file=submission_file,
    )

    with pytest.raises(
        IngestionSubmissionFileError,
        match="Ingestion job was not found",
    ):
        link_submission_file_to_job(
            database_session=session,
            submission_file_id="submission-file-123",
            job_id="missing-job",
            intake_status="queued",
        )

    assert session.commits == 0
