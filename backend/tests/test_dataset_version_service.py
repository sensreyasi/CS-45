import hashlib

import pytest

from app.services.dataset_version_service import (
    DatasetVersionError,
    InMemoryDatasetVersionRepository,
    decide_dataset_version,
    normalise_dataset_key,
)


def checksum(value: str) -> str:
    return hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()


def test_new_dataset_gets_version_one():
    repository = InMemoryDatasetVersionRepository()

    result = decide_dataset_version(
        repository=repository,
        dataset_name="Cancer Study",
        checksum_sha256=checksum("file-one"),
    )

    assert result.action == "new_dataset"
    assert result.version == 1
    assert result.duplicate is False


def test_same_checksum_is_duplicate():
    repository = InMemoryDatasetVersionRepository()

    file_checksum = checksum("same-file")

    repository.add_version(
        dataset_name="Cancer Study",
        version=1,
        checksum_sha256=file_checksum,
    )

    result = decide_dataset_version(
        repository=repository,
        dataset_name="Cancer Study",
        checksum_sha256=file_checksum,
    )

    assert result.action == "duplicate"
    assert result.version == 1
    assert result.duplicate is True


def test_different_checksum_creates_version_two():
    repository = InMemoryDatasetVersionRepository()

    repository.add_version(
        dataset_name="Cancer Study",
        version=1,
        checksum_sha256=checksum("file-one"),
    )

    result = decide_dataset_version(
        repository=repository,
        dataset_name="Cancer Study",
        checksum_sha256=checksum("file-two"),
    )

    assert result.action == "new_version"
    assert result.version == 2
    assert result.duplicate is False


def test_new_checksum_after_version_two_creates_version_three():
    repository = InMemoryDatasetVersionRepository()

    repository.add_version(
        "Cancer Study",
        1,
        checksum("file-one"),
    )

    repository.add_version(
        "Cancer Study",
        2,
        checksum("file-two"),
    )

    result = decide_dataset_version(
        repository,
        "Cancer Study",
        checksum("file-three"),
    )

    assert result.action == "new_version"
    assert result.version == 3


def test_duplicate_can_match_older_version():
    repository = InMemoryDatasetVersionRepository()

    first_checksum = checksum("file-one")

    repository.add_version(
        "Cancer Study",
        1,
        first_checksum,
    )

    repository.add_version(
        "Cancer Study",
        2,
        checksum("file-two"),
    )

    result = decide_dataset_version(
        repository,
        "Cancer Study",
        first_checksum,
    )

    assert result.action == "duplicate"
    assert result.version == 1
    assert result.duplicate is True


def test_dataset_name_is_normalised():
    assert (
        normalise_dataset_key(
            "  Cancer   Study  "
        )
        == "cancer study"
    )


def test_dataset_name_matching_is_case_insensitive():
    repository = InMemoryDatasetVersionRepository()

    file_checksum = checksum("same-file")

    repository.add_version(
        "Cancer Study",
        1,
        file_checksum,
    )

    result = decide_dataset_version(
        repository,
        "CANCER STUDY",
        file_checksum,
    )

    assert result.action == "duplicate"


def test_empty_dataset_name_rejected():
    repository = InMemoryDatasetVersionRepository()

    with pytest.raises(DatasetVersionError):
        decide_dataset_version(
            repository,
            "   ",
            checksum("file"),
        )


def test_invalid_checksum_rejected():
    repository = InMemoryDatasetVersionRepository()

    with pytest.raises(DatasetVersionError):
        decide_dataset_version(
            repository,
            "Cancer Study",
            "not-a-valid-sha256",
        )
