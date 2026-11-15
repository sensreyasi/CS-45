"""Regression tests for database-lock-guarded interrupted-job recovery."""

from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import ANY, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api.ingestions import get_authorization_policy
from app.main import app


class AllowAllAuthorization:
    def require_dataset_read(self, principal, dataset_id):
        return None

    def require_job_read(self, principal, job_id):
        return 1


def _allow_all_authorization():
    return AllowAllAuthorization()


app.dependency_overrides[
    get_authorization_policy
] = _allow_all_authorization

from app.services.job_recovery_lock import (
    _job_lock_key,
    try_job_lock,
)
from app.tasks.ingestion_tasks import process_ingestion_job

TEST_JOB_ID = "11111111-1111-1111-1111-111111111111"

ADMIN_HEADERS = {
    "Authorization": "Bearer admin-local-test-token"
}

VIEWER_HEADERS = {
    "Authorization": "Bearer viewer-local-test-token"
}

client = TestClient(app)


@contextmanager
def _owned_lock(_job_id):
    yield True


@contextmanager
def _busy_lock(_job_id):
    yield False


def _job(status):
    return SimpleNamespace(
        job_id=TEST_JOB_ID,
        status=status,
    )


def test_recovery_requires_authentication():
    response = client.post(
        f"/api/v1/ingestions/{TEST_JOB_ID}/recover"
    )

    assert response.status_code == 401


def test_recovery_rejects_viewer_role():
    response = client.post(
        f"/api/v1/ingestions/{TEST_JOB_ID}/recover",
        headers=VIEWER_HEADERS,
    )

    assert response.status_code == 403


def test_interrupted_processing_job_recovers_without_deleting_checkpoint():
    queued_job = _job("queued")

    with patch(
        "app.api.ingestions.get_ingestion_job",
        side_effect=[
            _job("processing"),
            _job("processing"),
        ],
    ) as get_job, patch(
        "app.api.ingestions.try_job_lock",
        _owned_lock,
    ), patch(
        "app.api.ingestions.update_job_status",
    ) as update_status, patch(
        "app.api.ingestions.prepare_job_retry",
        return_value=queued_job,
    ) as prepare, patch(
        "app.api.ingestions.process_ingestion_job.delay",
    ) as delay:
        response = client.post(
            f"/api/v1/ingestions/{TEST_JOB_ID}/recover",
            headers=ADMIN_HEADERS,
        )

    assert response.status_code == 200
    assert response.json() == {
        "job_id": TEST_JOB_ID,
        "status": "queued",
        "message": (
            "Interrupted ingestion recovery queued"
        ),
    }

    assert get_job.call_count == 2

    update_status.assert_called_once_with(
        database_session=ANY,
        job_id=TEST_JOB_ID,
        status="failed",
        error_message=(
            "Worker execution interrupted"
        ),
    )

    prepare.assert_called_once_with(
        database_session=ANY,
        job_id=TEST_JOB_ID,
    )

    delay.assert_called_once_with(
        TEST_JOB_ID
    )


def test_recovery_refuses_active_worker_without_changing_job_state():
    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=_job("processing"),
    ) as get_job, patch(
        "app.api.ingestions.try_job_lock",
        _busy_lock,
    ), patch(
        "app.api.ingestions.update_job_status",
    ) as update_status, patch(
        "app.api.ingestions.prepare_job_retry",
    ) as prepare, patch(
        "app.api.ingestions.process_ingestion_job.delay",
    ) as delay:
        response = client.post(
            f"/api/v1/ingestions/{TEST_JOB_ID}/recover",
            headers=ADMIN_HEADERS,
        )

    assert response.status_code == 409
    assert response.json() == {
        "detail": (
            "Ingestion job is already running"
        ),
    }

    get_job.assert_called_once()
    update_status.assert_not_called()
    prepare.assert_not_called()
    delay.assert_not_called()


@pytest.mark.parametrize(
    "status",
    [
        "completed",
        "completed_with_errors",
        "failed",
    ],
)
def test_recovery_refuses_jobs_that_are_not_processing(
    status,
):
    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=_job(status),
    ), patch(
        "app.api.ingestions.try_job_lock",
    ) as lock, patch(
        "app.api.ingestions.process_ingestion_job.delay",
    ) as delay:
        response = client.post(
            f"/api/v1/ingestions/{TEST_JOB_ID}/recover",
            headers=ADMIN_HEADERS,
        )

    assert response.status_code == 409
    lock.assert_not_called()
    delay.assert_not_called()


def test_recovery_does_not_restart_job_completed_during_lock_acquisition():
    with patch(
        "app.api.ingestions.get_ingestion_job",
        side_effect=[
            _job("processing"),
            _job("completed"),
        ],
    ), patch(
        "app.api.ingestions.try_job_lock",
        _owned_lock,
    ), patch(
        "app.api.ingestions.update_job_status",
    ) as update_status, patch(
        "app.api.ingestions.process_ingestion_job.delay",
    ) as delay:
        response = client.post(
            f"/api/v1/ingestions/{TEST_JOB_ID}/recover",
            headers=ADMIN_HEADERS,
        )

    assert response.status_code == 409
    update_status.assert_not_called()
    delay.assert_not_called()


def test_recovery_queue_failure_returns_safe_503_and_keeps_failed_job():
    with patch(
        "app.api.ingestions.get_ingestion_job",
        side_effect=[
            _job("processing"),
            _job("processing"),
        ],
    ), patch(
        "app.api.ingestions.try_job_lock",
        _owned_lock,
    ), patch(
        "app.api.ingestions.update_job_status",
    ) as update_status, patch(
        "app.api.ingestions.prepare_job_retry",
        return_value=_job("queued"),
    ), patch(
        "app.api.ingestions.process_ingestion_job.delay",
        side_effect=RuntimeError(
            "private broker details"
        ),
    ):
        response = client.post(
            f"/api/v1/ingestions/{TEST_JOB_ID}/recover",
            headers=ADMIN_HEADERS,
        )

    assert response.status_code == 503
    assert response.json() == {
        "detail": (
            "Ingestion queue is unavailable"
        ),
    }

    assert update_status.call_count == 2

    assert (
        update_status.call_args_list[-1].kwargs
        == {
            "database_session": ANY,
            "job_id": TEST_JOB_ID,
            "status": "failed",
            "error_message": (
                "Queue submission failed"
            ),
        }
    )

    assert (
        "private broker details"
        not in response.text
    )


def test_recovery_missing_job_returns_404():
    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=None,
    ), patch(
        "app.api.ingestions.try_job_lock",
    ) as lock:
        response = client.post(
            f"/api/v1/ingestions/{TEST_JOB_ID}/recover",
            headers=ADMIN_HEADERS,
        )

    assert response.status_code == 404
    lock.assert_not_called()


def test_duplicate_worker_cannot_process_a_job_owned_by_another_worker():
    with patch(
        "app.tasks.ingestion_tasks.try_job_lock",
        _busy_lock,
    ), patch(
        "app.tasks.ingestion_tasks._run_ingestion_job",
    ) as runner:
        result = process_ingestion_job(
            TEST_JOB_ID
        )

    assert result == {
        "job_id": TEST_JOB_ID,
        "status": "processing",
        "message": (
            "Ingestion job already processing"
        ),
    }

    runner.assert_not_called()


def test_worker_runs_only_while_it_owns_job_lock():
    with patch(
        "app.tasks.ingestion_tasks.try_job_lock",
        _owned_lock,
    ), patch(
        "app.tasks.ingestion_tasks._run_ingestion_job",
        return_value={
            "job_id": TEST_JOB_ID,
            "status": "completed",
        },
    ) as runner:
        result = process_ingestion_job(
            TEST_JOB_ID
        )

    assert result["status"] == "completed"

    runner.assert_called_once_with(
        TEST_JOB_ID
    )


def test_advisory_lock_key_is_stable_and_validated():
    assert (
        _job_lock_key(TEST_JOB_ID)
        == _job_lock_key(
            TEST_JOB_ID.upper()
        )
    )

    assert (
        _job_lock_key(TEST_JOB_ID)
        != _job_lock_key(

                "22222222-2222-2222-"
                "2222-222222222222"

        )
    )

    with pytest.raises(ValueError):
        _job_lock_key(
            "not-a-valid-job-id"
        )


def test_database_lock_releases_after_success():
    connection = MagicMock()

    (
        connection.execute
        .return_value.scalar
        .return_value
    ) = True

    engine = MagicMock()

    (
        engine.connect
        .return_value.__enter__
        .return_value
    ) = connection

    with patch(
        "app.services.job_recovery_lock.engine",
        engine,
    ), try_job_lock(
        TEST_JOB_ID
    ) as acquired:
        assert acquired is True

    assert connection.execute.call_count == 2
    assert connection.commit.call_count == 2

    connection.invalidate.assert_not_called()


def test_database_lock_does_not_unlock_another_workers_lock():
    connection = MagicMock()

    (
        connection.execute
        .return_value.scalar
        .return_value
    ) = False

    engine = MagicMock()

    (
        engine.connect
        .return_value.__enter__
        .return_value
    ) = connection

    with patch(
        "app.services.job_recovery_lock.engine",
        engine,
    ), try_job_lock(
        TEST_JOB_ID
    ) as acquired:
        assert acquired is False

    connection.execute.assert_called_once()

    connection.commit.assert_called_once()


def test_database_lock_releases_even_if_protected_work_raises():
    connection = MagicMock()

    (
        connection.execute
        .return_value.scalar
        .return_value
    ) = True

    engine = MagicMock()

    (
        engine.connect
        .return_value.__enter__
        .return_value
    ) = connection

    with patch(
        "app.services.job_recovery_lock.engine",
        engine,
    ), pytest.raises(RuntimeError), try_job_lock(
        TEST_JOB_ID
    ) as acquired:
        assert acquired is True

        raise RuntimeError(
            "worker interrupted"
        )

    assert connection.execute.call_count == 2
    assert connection.commit.call_count == 2


def test_recovery_releases_lock_before_enqueueing():
    """A worker can acquire the lock as soon as recovery is queued."""

    state = {
        "locked": False,
    }

    @contextmanager
    def tracked_lock(_job_id):
        state["locked"] = True

        try:
            yield True
        finally:
            state["locked"] = False

    def queue_when_unlocked(_job_id):
        assert state["locked"] is False

    with patch(
        "app.api.ingestions.get_ingestion_job",
        side_effect=[
            _job("processing"),
            _job("processing"),
        ],
    ), patch(
        "app.api.ingestions.try_job_lock",
        tracked_lock,
    ), patch(
        "app.api.ingestions.update_job_status",
    ), patch(
        "app.api.ingestions.prepare_job_retry",
        return_value=_job("queued"),
    ), patch(
        "app.api.ingestions.process_ingestion_job.delay",
        side_effect=queue_when_unlocked,
    ) as queue:
        response = client.post(
            f"/api/v1/ingestions/{TEST_JOB_ID}/recover",
            headers=ADMIN_HEADERS,
        )

    assert response.status_code == 200
    assert state["locked"] is False

    queue.assert_called_once_with(
        TEST_JOB_ID
    )


@pytest.mark.parametrize("publish_fails", [False, True])
def test_recovery_republishes_queued_child_without_resetting_it(publish_fails):
    broker_error = ConnectionError("broker unavailable") if publish_fails else None
    with (
        patch("app.api.ingestions.get_ingestion_job", return_value=_job("queued")),
        patch("app.api.ingestions.try_job_lock", _owned_lock),
        patch("app.api.ingestions.update_job_status") as update_status,
        patch("app.api.ingestions.prepare_job_retry") as prepare,
        patch("app.api.ingestions.emit_ingestion_audit_event"),
        patch(
            "app.api.ingestions.process_ingestion_job.delay",
            side_effect=broker_error,
        ) as delay,
    ):
        response = client.post(
            f"/api/v1/ingestions/{TEST_JOB_ID}/recover",
            headers=ADMIN_HEADERS,
        )

    delay.assert_called_once_with(TEST_JOB_ID)
    update_status.assert_not_called()
    prepare.assert_not_called()
    if publish_fails:
        assert response.status_code == 503
    else:
        assert response.status_code == 200
        assert response.json()["job_id"] == TEST_JOB_ID
        assert response.json()["status"] == "queued"
