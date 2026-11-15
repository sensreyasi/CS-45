"""Completion accounting for intentionally skipped scientific rows."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.services import database_service as service


def test_completion_includes_skipped_records(monkeypatch):
    job = SimpleNamespace(skipped_records=196)
    monkeypatch.setattr(service, "get_ingestion_job", Mock(return_value=job))
    commit = Mock(side_effect=lambda session, model: model)
    monkeypatch.setattr(service, "_commit_and_refresh", commit)
    session = Mock()

    result = service.complete_job(
        database_session=session,
        job_id="verification-job",
        total_records=510,
        accepted_count=314,
        rejected_count=0,
        skipped_count=196,
    )

    assert result is job
    assert job.total_records == 510
    assert job.accepted_records == 314
    assert job.rejected_records == 0
    assert job.skipped_records == 196
    assert job.status == "completed"
    commit.assert_called_once_with(session, job)


@pytest.mark.parametrize("skipped_count", [-1, 195])
def test_invalid_skip_accounting_cannot_commit(monkeypatch, skipped_count):
    commit = Mock()
    monkeypatch.setattr(service, "_commit_and_refresh", commit)

    with pytest.raises(ValueError):
        service.complete_job(
            database_session=Mock(),
            job_id="verification-job",
            total_records=510,
            accepted_count=314,
            rejected_count=0,
            skipped_count=skipped_count,
        )

    commit.assert_not_called()
