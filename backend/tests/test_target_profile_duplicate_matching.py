"""Regression tests for target-version duplicate isolation."""

from types import SimpleNamespace
from uuid import UUID

import pytest

from app.services import dataset_scoped_duplicate_service as service

TARGET_A = "11111111-1111-4111-8111-111111111111"
TARGET_B = "22222222-2222-4222-8222-222222222222"


class CandidateSession:
    def __init__(self, jobs):
        self.jobs = jobs

    def scalars(self, statement):
        return self

    def all(self):
        return self.jobs


@pytest.mark.parametrize(
    ("selected", "existing", "matches"),
    [
        (None, None, True),
        (TARGET_A, TARGET_A, True),
        (UUID(TARGET_A), TARGET_A, True),
        (TARGET_A, TARGET_B, False),
        (TARGET_A, None, False),
        (None, TARGET_A, False),
    ],
)
def test_duplicate_requires_identical_target_version(
    selected, existing, matches,
):
    job = SimpleNamespace(
        schema_configuration_version_id=None,
        target_profile_version_id=existing,
    )
    result = service._find_duplicate_job(
        database_session=CandidateSession([job]),
        dataset=SimpleNamespace(id=1),
        checksum_sha256="a" * 64,
        statuses=service.REUSABLE_JOB_STATUSES,
        target_profile_version_id=selected,
    )

    assert result is (job if matches else None)


def test_duplicate_search_continues_past_different_target():
    wrong = SimpleNamespace(
        schema_configuration_version_id=None,
        target_profile_version_id=TARGET_B,
    )
    correct = SimpleNamespace(
        schema_configuration_version_id=None,
        target_profile_version_id=TARGET_A,
    )

    result = service._find_duplicate_job(
        database_session=CandidateSession([wrong, correct]),
        dataset=SimpleNamespace(id=1),
        checksum_sha256="a" * 64,
        statuses=service.REUSABLE_JOB_STATUSES,
        target_profile_version_id=TARGET_A,
    )

    assert result is correct
