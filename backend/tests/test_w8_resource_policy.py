from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.auth.authorization_contract import Principal
from app.auth.resource_policy import DatabaseAuthorizationPolicy


class FakeScopeReader:
    def __init__(
        self,
        *,
        owners=None,
        grants=None,
        jobs=None,
    ):
        self.owners = owners or {}
        self.grants = grants or set()
        self.jobs = jobs or {}

    def get_dataset_owner_sub(self, dataset_id):
        return self.owners.get(dataset_id)

    def has_dataset_read_grant(
        self,
        dataset_id,
        subject,
    ):
        return (
            dataset_id,
            subject,
        ) in self.grants

    def get_job_dataset_id(self, job_id):
        return self.jobs.get(job_id)


def principal(subject, role="VIEWER"):
    return Principal.from_verified_claims(
        {
            "sub": subject,
            "role": role,
        }
    )


def test_dataset_owner_can_read_dataset():
    policy = DatabaseAuthorizationPolicy(
        FakeScopeReader(
            owners={10: "viewer-a"},
        )
    )

    policy.require_dataset_read(
        principal("viewer-a"),
        10,
    )


def test_explicitly_permitted_viewer_can_read_dataset():
    policy = DatabaseAuthorizationPolicy(
        FakeScopeReader(
            owners={10: "owner"},
            grants={(10, "viewer-a")},
        )
    )

    policy.require_dataset_read(
        principal("viewer-a"),
        10,
    )


def test_unpermitted_viewer_receives_404():
    policy = DatabaseAuthorizationPolicy(
        FakeScopeReader(
            owners={10: "viewer-a"},
        )
    )

    with pytest.raises(
        HTTPException
    ) as failure:
        policy.require_dataset_read(
            principal("viewer-b"),
            10,
        )

    assert failure.value.status_code == 404


def test_admin_retains_global_dataset_access():
    policy = DatabaseAuthorizationPolicy(
        FakeScopeReader(
            owners={10: "viewer-a"},
        )
    )

    policy.require_dataset_read(
        principal(
            "admin-a",
            role="ADMIN",
        ),
        10,
    )


def test_job_access_inherits_dataset_scope():
    policy = DatabaseAuthorizationPolicy(
        FakeScopeReader(
            owners={10: "viewer-a"},
            jobs={"job-a": 10},
        )
    )

    assert (
        policy.require_job_read(
            principal("viewer-a"),
            "job-a",
        )
        == 10
    )


@pytest.mark.parametrize(
    "job_id",
    [
        "missing-job",
        "job-a",
    ],
)
def test_missing_and_inaccessible_jobs_share_404(
    job_id,
):
    policy = DatabaseAuthorizationPolicy(
        FakeScopeReader(
            owners={10: "viewer-a"},
            jobs={"job-a": 10},
        )
    )

    with pytest.raises(
        HTTPException
    ) as failure:
        policy.require_job_read(
            principal("viewer-b"),
            job_id,
        )

    assert failure.value.status_code == 404
    assert (
        failure.value.detail
        == "Ingestion job not found"
    )
