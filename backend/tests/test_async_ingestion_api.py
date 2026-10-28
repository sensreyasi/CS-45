from types import SimpleNamespace
from unittest.mock import ANY, patch

import pytest
from fastapi import HTTPException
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


client = TestClient(app)

TEST_JOB_ID = "11111111-1111-1111-1111-111111111111"

ADMIN_HEADERS = {
    "Authorization": "Bearer admin-local-test-token"
}

VIEWER_HEADERS = {
    "Authorization": "Bearer viewer-local-test-token"
}


def test_get_ingestion_status_uses_real_progress_counts():
    job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="processing",
        total_records=100,
        processed_records=45,
        accepted_records=30,
        rejected_records=10,
        skipped_records=5,
        error_count=12,
    )

    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=job,
    ):
        response = client.get(
            f"/api/v1/ingestions/{TEST_JOB_ID}",
            headers=VIEWER_HEADERS,
        )

    assert response.status_code == 200

    assert response.json() == {
        "job_id": TEST_JOB_ID,
        "status": "processing",
        "total_records": 100,
        "processed_records": 45,
        "accepted_records": 30,
        "rejected_records": 10,
        "skipped_records": 5,
        "error_count": 12,
    }


def test_get_missing_ingestion_returns_404():
    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=None,
    ):
        response = client.get(
            f"/api/v1/ingestions/{TEST_JOB_ID}",
             headers=VIEWER_HEADERS,
        )

    assert response.status_code == 404

    assert response.json() == {
        "detail": "Ingestion job not found"
    }


def test_invalid_status_job_id_returns_404():
    with patch(
        "app.api.ingestions.get_ingestion_job",
        side_effect=ValueError(
            "job_id must be a valid UUID"
        ),
    ):
        response = client.get(
            "/api/v1/ingestions/not-a-valid-job-id",
            headers=VIEWER_HEADERS,
        )

    assert response.status_code == 404

    assert response.json() == {
        "detail": "Ingestion job not found"
    }

def test_get_ingestion_status_requires_authentication():
    response = client.get(
        f"/api/v1/ingestions/{TEST_JOB_ID}",

    )

    assert response.status_code == 401

def test_get_ingestion_rejections_requires_authentication():
    response = client.get(
        f"/api/v1/ingestions/{TEST_JOB_ID}/rejections"
    )

    assert response.status_code == 401

def test_retry_ingestion_requires_admin():
    response = client.post(
        f"/api/v1/ingestions/{TEST_JOB_ID}/retry",
        headers={
            "Authorization": "Bearer viewer-local-test-token"
        },
    )

    assert response.status_code == 403

def test_get_ingestion_status_allows_admin():
    job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="processing",
        total_records=10,
        processed_records=5,
        accepted_records=4,
        rejected_records=1,
        error_count=0,
    )

    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=job,
    ):
        response = client.get(
            f"/api/v1/ingestions/{TEST_JOB_ID}",
            headers={
                "Authorization": "Bearer admin-local-test-token"
            },
        )

    assert response.status_code == 200

def test_get_ingestion_status_allows_viewer():
    job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="processing",
        total_records=10,
        processed_records=5,
        accepted_records=4,
        rejected_records=1,
        error_count=0,
    )

    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=job,
    ):
        response = client.get(
            f"/api/v1/ingestions/{TEST_JOB_ID}",
            headers={
                "Authorization": "Bearer viewer-local-test-token"
            },
        )

    assert response.status_code == 200

def test_get_ingestion_rejections_allows_viewer():
    with patch(
        "app.api.ingestions.get_rejection_page",
        return_value=([], 0),
    ):
        response = client.get(
            f"/api/v1/ingestions/{TEST_JOB_ID}/rejections",
            headers={
                "Authorization": "Bearer viewer-local-test-token"
            },
        )

    assert response.status_code == 200


def test_cross_user_rejection_access_returns_404_before_query():
    class DenyCrossUserAuthorization:
        def require_dataset_read(
            self,
            principal,
            dataset_id,
        ):
            raise HTTPException(
                status_code=404,
                detail="Dataset not found",
            )

        def require_job_read(
            self,
            principal,
            job_id,
        ):
            raise HTTPException(
                status_code=404,
                detail="Ingestion job not found",
            )

    previous_override = (
        app.dependency_overrides.get(
            get_authorization_policy
        )
    )

    app.dependency_overrides[
        get_authorization_policy
    ] = lambda: DenyCrossUserAuthorization()

    try:
        with patch(
            "app.api.ingestions.get_rejection_page"
        ) as rejection_query:
            response = client.get(
                (
                    f"/api/v1/ingestions/"
                    f"{TEST_JOB_ID}/rejections"
                ),
                headers=VIEWER_HEADERS,
            )

        assert response.status_code == 404
        assert response.json() == {
            "detail": "Ingestion job not found"
        }

        # Authorization must fail before rejection
        # rows or totals are queried.
        rejection_query.assert_not_called()

    finally:
        if previous_override is None:
            app.dependency_overrides.pop(
                get_authorization_policy,
                None,
            )
        else:
            app.dependency_overrides[
                get_authorization_policy
            ] = previous_override


def test_get_rejections_returns_structured_reasons():
    first_error = SimpleNamespace(
        id=2,
        source_line=11,
        field_path="position",
        reason_code="INVALID_TYPE",
        message="Value must be an integer",
    )

    second_error = SimpleNamespace(
        id=1,
        source_line=11,
        field_path="p_value",
        reason_code="MAXIMUM_VALUE",
        message=(
            "Value must be less than or equal to 1"
        ),
    )

    rejected_row = SimpleNamespace(
        row_number=5,
        source_line=11,
        error_reason="Legacy error text",
        validation_errors=[
            first_error,
            second_error,
        ],
    )

    with patch(
        "app.api.ingestions.get_rejection_page",
        return_value=(
            [rejected_row],
            1,
        ),
    ) as rejection_page:
       response = client.get(
           f"/api/v1/ingestions/{TEST_JOB_ID}/rejections?limit=10&offset=0",
           headers=VIEWER_HEADERS,
        )

    assert response.status_code == 200

    rejection_page.assert_called_once_with(
        database_session=ANY,
        job_id=TEST_JOB_ID,
        limit=10,
        offset=0,
    )

    assert response.json() == {
        "job_id": TEST_JOB_ID,
        "total": 1,
        "limit": 10,
        "offset": 0,
        "rejections": [
            {
                "record_index": 5,
                "source_line": 11,
                "field_path": "p_value",
                "reason_code": "MAXIMUM_VALUE",
                "message": (
                    "Value must be less than "
                    "or equal to 1"
                ),
            },
            {
                "record_index": 5,
                "source_line": 11,
                "field_path": "position",
                "reason_code": "INVALID_TYPE",
                "message": (
                    "Value must be an integer"
                ),
            },
        ],
    }


def test_get_rejections_uses_legacy_fallback():
    rejected_row = SimpleNamespace(
        row_number=3,
        source_line=4,
        error_reason="Legacy validation error",
        validation_errors=[],
    )

    with patch(
        "app.api.ingestions.get_rejection_page",
        return_value=(
            [rejected_row],
            1,
        ),
    ):
        response = client.get(
            f"/api/v1/ingestions/{TEST_JOB_ID}/rejections",
            headers=VIEWER_HEADERS,
       )

    assert response.status_code == 200

    assert response.json()["rejections"] == [
        {
            "record_index": 3,
            "source_line": 4,
            "field_path": None,
            "reason_code": "VALIDATION_ERROR",
            "message": "Legacy validation error",
        }
    ]


def test_get_rejections_sanitises_messages():
    unsafe_message = (
        "password=SuperSecret123 at "
        "/var/lib/app/secrets/data.csv "
        "<script>alert('x')</script>"
    )

    structured_error = SimpleNamespace(
        id=1,
        source_line=7,
        field_path="variant_id",
        reason_code="VALIDATION_ERROR",
        message=unsafe_message,
    )

    structured_row = SimpleNamespace(
        row_number=1,
        source_line=7,
        error_reason="Legacy error",
        validation_errors=[structured_error],
    )

    legacy_row = SimpleNamespace(
        row_number=2,
        source_line=8,
        error_reason=unsafe_message,
        validation_errors=[],
    )

    with patch(
        "app.api.ingestions.get_rejection_page",
        return_value=(
            [structured_row, legacy_row],
            2,
        ),
    ):
        response = client.get(
            (
                f"/api/v1/ingestions/"
                f"{TEST_JOB_ID}/rejections"
            ),
            headers=VIEWER_HEADERS,
        )

    assert response.status_code == 200

    messages = [
        rejection["message"]
        for rejection
        in response.json()["rejections"]
    ]

    assert len(messages) == 2

    for message in messages:
        assert "SuperSecret123" not in message
        assert "/var/lib/app/secrets" not in message
        assert "<script>" not in message
        assert "[redacted]" in message
        assert "[internal path removed]" in message
        assert "&lt;script&gt;" in message

def test_get_rejections_missing_job_returns_404():
    with patch(
        "app.api.ingestions.get_rejection_page",
        side_effect=ValueError(
            "Ingestion job does not exist"
        ),
    ):
        response = client.get(
            f"/api/v1/ingestions/{TEST_JOB_ID}/rejections",
            headers=VIEWER_HEADERS,
        )

    assert response.status_code == 404

    assert response.json() == {
        "detail": "Ingestion job not found"
    }


def test_rejection_pagination_rejects_invalid_limit():
    response = client.get(
        f"/api/v1/ingestions/{TEST_JOB_ID}/rejections?limit=0",
        headers=VIEWER_HEADERS,
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "status",
    [
        "running",
        "processing",
    ],
)
def test_retry_refuses_running_job(status):
    job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status=status,
    )

    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=job,
    ), patch(
        "app.api.ingestions.prepare_job_retry"
    ) as prepare_retry, patch(
        "app.api.ingestions."
        "process_ingestion_job.delay"
    ) as queue_task:
       response = client.post(
           f"/api/v1/ingestions/{TEST_JOB_ID}/retry",
            headers=ADMIN_HEADERS,
    )
    assert response.status_code == 409

    assert response.json() == {
        "detail": "Ingestion job is already running"
    }

    prepare_retry.assert_not_called()
    queue_task.assert_not_called()


def test_retry_refuses_non_failed_job():
    job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="completed",
    )

    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=job,
    ), patch(
        "app.api.ingestions.prepare_job_retry"
    ) as prepare_retry:
        response = client.post(
            f"/api/v1/ingestions/{TEST_JOB_ID}/retry",
            headers=ADMIN_HEADERS,
        )

    assert response.status_code == 409

    assert response.json() == {
        "detail": (
            "Only failed ingestion jobs "
            "can be retried"
        )
    }

    prepare_retry.assert_not_called()


def test_retry_failed_job_prepares_and_queues_job():
    failed_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="failed",
    )

    queued_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="queued",
    )

    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=failed_job,
    ), patch(
        "app.api.ingestions.prepare_job_retry",
        return_value=queued_job,
    ) as prepare_retry, patch(
        "app.api.ingestions."
        "process_ingestion_job.delay"
    ) as queue_task:
        response = client.post(
            f"/api/v1/ingestions/{TEST_JOB_ID}/retry",
            headers=ADMIN_HEADERS,
        )

    assert response.status_code == 200

    assert response.json() == {
        "job_id": TEST_JOB_ID,
        "status": "queued",
        "message": "Ingestion retry queued",
    }

    prepare_retry.assert_called_once_with(
        database_session=ANY,
        job_id=TEST_JOB_ID,
    )

    queue_task.assert_called_once_with(
        TEST_JOB_ID
    )


def test_retry_prepare_failure_returns_409():
    failed_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="failed",
    )

    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=failed_job,
    ), patch(
        "app.api.ingestions.prepare_job_retry",
        side_effect=ValueError(
            "Retry cannot be prepared"
        ),
    ), patch(
        "app.api.ingestions."
        "process_ingestion_job.delay"
    ) as queue_task:
       response = client.post(
           f"/api/v1/ingestions/{TEST_JOB_ID}/retry",
           headers=ADMIN_HEADERS,
        )

    assert response.status_code == 409

    assert response.json() == {
        "detail": (
            "Ingestion job cannot currently "
            "be retried"
        )
    }

    queue_task.assert_not_called()


def test_retry_queue_failure_marks_job_failed():
    failed_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="failed",
    )

    queued_job = SimpleNamespace(
        job_id=TEST_JOB_ID,
        status="queued",
    )

    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=failed_job,
    ), patch(
        "app.api.ingestions.prepare_job_retry",
        return_value=queued_job,
    ), patch(
        "app.api.ingestions."
        "process_ingestion_job.delay",
        side_effect=RuntimeError(
            "broker unavailable"
        ),
    ), patch(
        "app.api.ingestions.update_job_status"
    ) as update_status:
        response = client.post(
            f"/api/v1/ingestions/{TEST_JOB_ID}/retry",
            headers=ADMIN_HEADERS,
        )

    assert response.status_code == 503

    assert response.json() == {
        "detail": "Ingestion queue is unavailable"
    }

    update_status.assert_called_once_with(
        database_session=ANY,
        job_id=TEST_JOB_ID,
        status="failed",
        error_message="Queue submission failed",
    )


def test_retry_missing_job_returns_404():
    with patch(
        "app.api.ingestions.get_ingestion_job",
        return_value=None,
    ), patch(
        "app.api.ingestions.prepare_job_retry"
    ) as prepare_retry:
        response = client.post(
             f"/api/v1/ingestions/{TEST_JOB_ID}/retry",
             headers=ADMIN_HEADERS,
        )

    assert response.status_code == 404

    assert response.json() == {
        "detail": "Ingestion job not found"
    }

    prepare_retry.assert_not_called()


def test_openapi_documents_ingestion_responses():
    paths = app.openapi()["paths"]

    status_responses = paths[
        "/api/v1/ingestions/{job_id}"
    ]["get"]["responses"]

    rejection_responses = paths[
        "/api/v1/ingestions/{job_id}/rejections"
    ]["get"]["responses"]

    retry_responses = paths[
        "/api/v1/ingestions/{job_id}/retry"
    ]["post"]["responses"]

    assert {
        "200",
        "404",
        "422",
    }.issubset(status_responses)

    assert {
        "200",
        "404",
        "422",
    }.issubset(rejection_responses)

    assert {
        "200",
        "404",
        "409",
        "422",
        "503",
    }.issubset(retry_responses)