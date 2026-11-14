from types import SimpleNamespace

import pytest

from app.auth.authorization_contract import Principal
from app.models.database_models import (
    IngestionJob,
    IngestionSubmission,
    IngestionSubmissionFile,
)
from app.services.ingestion_submission_file_service import (
    IngestionSubmissionFileError,
    get_authorized_drive_submission_file,
    get_submission_file,
    link_submission_file_to_job,
    mark_submission_file_failure,
)


class FakeSession:
    def __init__(
        self,
        submission_file=None,
        submission=None,
        job=None,
    ):
        self.submission_file = submission_file
        self.submission = submission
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

        if model is IngestionSubmission:
            if (
                self.submission is not None
                and str(self.submission.id) == str(key)
            ):
                return self.submission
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


def make_drive_item(
    *,
    owner="user-123",
    source="google_drive",
    drive_file_id="persisted-drive-id",
    file_asset_id=None,
    ingestion_job_id=None,
):
    submission = SimpleNamespace(
        id="submission-123",
        submitted_by=owner,
    )

    item = SimpleNamespace(
        id="submission-file-123",
        submission_id=submission.id,
        source=source,
        drive_file_id=drive_file_id,
        original_filename="variants.json",
        schema_configuration_version_id="schema-pinned-123",
        target_profile_version_id="profile-pinned-456",
        file_asset_id=file_asset_id,
        ingestion_job_id=ingestion_job_id,
        intake_status="pending",
        error_code=None,
    )

    return submission, item


def test_authorized_drive_submission_file_is_returned():
    submission, item = make_drive_item()

    session = FakeSession(
        submission_file=item,
        submission=submission,
    )

    principal = Principal(
        sub="user-123",
        role="ADMIN",
    )

    result = get_authorized_drive_submission_file(
        database_session=session,
        submission_file_id=item.id,
        principal=principal,
    )

    assert result is item
    assert result.drive_file_id == "persisted-drive-id"


def test_other_owner_is_not_authorized():
    submission, item = make_drive_item(
        owner="different-user",
    )

    session = FakeSession(
        submission_file=item,
        submission=submission,
    )

    principal = Principal(
        sub="user-123",
        role="ADMIN",
    )

    with pytest.raises(
        IngestionSubmissionFileError,
        match="not found",
    ):
        get_authorized_drive_submission_file(
            database_session=session,
            submission_file_id=item.id,
            principal=principal,
        )


def test_viewer_cannot_modify_drive_submission():
    submission, item = make_drive_item()

    session = FakeSession(
        submission_file=item,
        submission=submission,
    )

    principal = Principal(
        sub="user-123",
        role="VIEWER",
    )

    with pytest.raises(
        IngestionSubmissionFileError,
        match="Insufficient permissions",
    ):
        get_authorized_drive_submission_file(
            database_session=session,
            submission_file_id=item.id,
            principal=principal,
        )


def test_non_drive_item_is_rejected():
    submission, item = make_drive_item(
        source="local",
    )

    session = FakeSession(
        submission_file=item,
        submission=submission,
    )

    principal = Principal(
        sub="user-123",
        role="ADMIN",
    )

    with pytest.raises(
        IngestionSubmissionFileError,
        match="not a Google Drive item",
    ):
        get_authorized_drive_submission_file(
            database_session=session,
            submission_file_id=item.id,
            principal=principal,
        )


def test_link_submission_file_to_job_sets_links():
    _, item = make_drive_item()

    job = SimpleNamespace(
        job_id="job-123",
        file_id=77,
    )

    session = FakeSession(
        submission_file=item,
        job=job,
    )

    updated = link_submission_file_to_job(
        database_session=session,
        submission_file_id=item.id,
        job_id=job.job_id,
        intake_status="queued",
    )

    assert updated.file_asset_id == 77
    assert updated.ingestion_job_id == "job-123"
    assert updated.intake_status == "queued"
    assert updated.error_code is None
    assert session.commits == 1


def test_unlinked_failure_records_safe_failure():
    _, item = make_drive_item()

    session = FakeSession(
        submission_file=item,
    )

    updated = mark_submission_file_failure(
        database_session=session,
        submission_file_id=item.id,
        intake_status="retrieval_failed",
        error_code="FILE_ACCESS_DENIED",
    )

    assert updated.intake_status == "retrieval_failed"
    assert updated.error_code == "FILE_ACCESS_DENIED"
    assert updated.file_asset_id is None
    assert updated.ingestion_job_id is None
    assert session.commits == 1


def test_failed_retry_preserves_existing_successful_link():
    _, item = make_drive_item(
        file_asset_id=77,
        ingestion_job_id="existing-job-123",
    )

    item.intake_status = "completed"
    item.error_code = None

    session = FakeSession(
        submission_file=item,
    )

    updated = mark_submission_file_failure(
        database_session=session,
        submission_file_id=item.id,
        intake_status="retrieval_failed",
        error_code="FILE_ACCESS_DENIED",
    )

    assert updated.file_asset_id == 77
    assert updated.ingestion_job_id == "existing-job-123"
    assert updated.intake_status == "completed"
    assert updated.error_code is None

    # Nothing should be persisted because the successful result wins.
    assert session.commits == 0
    assert session.refreshed == []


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
