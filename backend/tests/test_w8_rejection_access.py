from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from app.auth.authorization_contract import Principal
from app.services.rejection_access import (
    load_rejections_after_authorization,
)

JOB_ID = "11111111-1111-1111-1111-111111111111"


class AllowJobReadPolicy:
    """Fake policy representing an authorized dataset/job."""

    def require_job_read(
        self,
        principal: Principal,
        job_id: str,
    ) -> int:
        assert principal.sub == "w8-test-viewer-a-01"
        assert principal.role == "VIEWER"
        assert job_id == JOB_ID
        return 10


class DenyJobReadPolicy:
    """Fake policy representing another user's inaccessible job."""

    def require_job_read(
        self,
        principal: Principal,
        job_id: str,
    ) -> int:
        raise HTTPException(
            status_code=404,
            detail="Ingestion job not found",
        )


def viewer(subject: str) -> Principal:
    return Principal.from_verified_claims(
        {
            "sub": subject,
            "role": "VIEWER",
        }
    )


def test_unpermitted_viewer_cannot_load_rejection_results():
    load_job = Mock()
    load_rejections = Mock()

    with pytest.raises(HTTPException) as failure:
        load_rejections_after_authorization(
            principal=viewer("w8-test-viewer-b-01"),
            job_id=JOB_ID,
            authorization=DenyJobReadPolicy(),
            load_job=load_job,
            load_rejections=load_rejections,
            limit=10,
            offset=0,
        )

    assert failure.value.status_code == 404
    assert failure.value.detail == "Ingestion job not found"

    load_job.assert_not_called()
    load_rejections.assert_not_called()


def test_permitted_viewer_loads_rejections_after_authorization():
    job = SimpleNamespace(job_id=JOB_ID)

    load_job = Mock(return_value=job)
    load_rejections = Mock(
        return_value=(["rejection-1", "rejection-2"], 7)
    )

    result = load_rejections_after_authorization(
        principal=viewer("w8-test-viewer-a-01"),
        job_id=JOB_ID,
        authorization=AllowJobReadPolicy(),
        load_job=load_job,
        load_rejections=load_rejections,
        limit=10,
        offset=20,
    )

    assert result == (
        ["rejection-1", "rejection-2"],
        7,
    )

    load_job.assert_called_once_with(JOB_ID)

    load_rejections.assert_called_once_with(
        job_id=JOB_ID,
        limit=10,
        offset=20,
    )