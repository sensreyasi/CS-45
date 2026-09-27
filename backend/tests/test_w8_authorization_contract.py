"""W8-01 contract tests with a fake policy, not a production policy test."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException

from app.auth.authorization_contract import (
    Principal,
    load_job_after_authorization,
)

JOB_ID = "11111111-1111-1111-1111-111111111111"
MISSING_JOB_ID = "22222222-2222-2222-2222-222222222222"


class FakeAuthorization:
    """Mock policy implementing the agreed interface without a database."""

    def __init__(self):
        self.calls = []

    def require_job_read(self, principal, job_id):
        self.calls.append((principal.sub, principal.role, job_id))

        if job_id != JOB_ID:
            raise HTTPException(
                status_code=404,
                detail="Ingestion job not found",
            )

        if principal.role == "ADMIN":
            return 10

        if principal.sub in (
            "w8-test-viewer-a-01",
            "w8-test-viewer-granted-01",
        ):
            return 10

        raise HTTPException(
            status_code=404,
            detail="Ingestion job not found",
        )


def principal(subject, role):
    return Principal.from_verified_claims(
        {"sub": subject, "role": role}
    )


@pytest.mark.parametrize(
    "claims",
    [
        {},
        {"role": "VIEWER"},
        {"sub": "", "role": "VIEWER"},
        {"sub": " ", "role": "VIEWER"},
        {"sub": " viewer-a ", "role": "VIEWER"},
        {"sub": 42, "role": "VIEWER"},
        {"sub": "viewer-a"},
        {"sub": "viewer-a", "role": "OWNER"},
        {"sub": "viewer-a", "role": "viewer"},
    ],
)
def test_invalid_principal_claims_are_rejected(claims):
    with pytest.raises(ValueError):
        Principal.from_verified_claims(claims)


@pytest.mark.parametrize(
    "subject, role",
    [
        ("w8-test-admin-01", "ADMIN"),
        ("w8-test-viewer-a-01", "VIEWER"),
        ("w8-test-viewer-b-01", "VIEWER"),
    ],
)
def test_test_identities_have_distinct_valid_principals(subject, role):
    result = principal(subject, role)
    assert result.sub == subject
    assert result.role == role


@pytest.mark.parametrize(
    "subject, role",
    [
        ("w8-test-admin-01", "ADMIN"),
        ("w8-test-viewer-a-01", "VIEWER"),
        ("w8-test-viewer-granted-01", "VIEWER"),
    ],
)
def test_authorized_read_loads_job_after_policy_check(subject, role):
    policy = FakeAuthorization()
    job = SimpleNamespace(job_id=JOB_ID)
    load_job = Mock(return_value=job)

    result = load_job_after_authorization(
        principal=principal(subject, role),
        job_id=JOB_ID,
        authorization=policy,
        load_job=load_job,
    )

    assert result is job
    assert policy.calls == [(subject, role, JOB_ID)]
    load_job.assert_called_once_with(JOB_ID)


def test_unpermitted_viewer_cannot_load_another_viewers_job():
    policy = FakeAuthorization()
    load_job = Mock()

    with pytest.raises(HTTPException) as failure:
        load_job_after_authorization(
            principal=principal("w8-test-viewer-b-01", "VIEWER"),
            job_id=JOB_ID,
            authorization=policy,
            load_job=load_job,
        )

    assert failure.value.status_code == 404
    assert failure.value.detail == "Ingestion job not found"
    load_job.assert_not_called()


def test_missing_job_and_inaccessible_job_have_same_read_denial():
    policy = FakeAuthorization()
    load_job = Mock()
    viewer = principal("w8-test-viewer-b-01", "VIEWER")

    details = []
    for job_id in (JOB_ID, MISSING_JOB_ID):
        with pytest.raises(HTTPException) as failure:
            load_job_after_authorization(
                principal=viewer,
                job_id=job_id,
                authorization=policy,
                load_job=load_job,
            )
        details.append(
            (failure.value.status_code, failure.value.detail)
        )

    assert details == [
        (404, "Ingestion job not found"),
        (404, "Ingestion job not found"),
    ]
    load_job.assert_not_called()


def test_viewer_mutation_denied_before_policy_or_job_lookup():
    policy = FakeAuthorization()
    load_job = Mock()

    with pytest.raises(HTTPException) as failure:
        load_job_after_authorization(
            principal=principal("w8-test-viewer-a-01", "VIEWER"),
            job_id=JOB_ID,
            authorization=policy,
            load_job=load_job,
            admin_only=True,
        )

    assert failure.value.status_code == 403
    assert policy.calls == []
    load_job.assert_not_called()


def test_admin_mutation_passes_role_and_resource_checks():
    policy = FakeAuthorization()
    job = SimpleNamespace(job_id=JOB_ID)
    load_job = Mock(return_value=job)

    result = load_job_after_authorization(
        principal=principal("w8-test-admin-01", "ADMIN"),
        job_id=JOB_ID,
        authorization=policy,
        load_job=load_job,
        admin_only=True,
    )

    assert result is job
    assert policy.calls == [
        ("w8-test-admin-01", "ADMIN", JOB_ID)
    ]
    load_job.assert_called_once_with(JOB_ID)


def test_missing_job_after_authorization_returns_404():
    policy = FakeAuthorization()
    load_job = Mock(return_value=None)

    with pytest.raises(HTTPException) as failure:
        load_job_after_authorization(
            principal=principal("w8-test-admin-01", "ADMIN"),
            job_id=JOB_ID,
            authorization=policy,
            load_job=load_job,
        )

    assert failure.value.status_code == 404
