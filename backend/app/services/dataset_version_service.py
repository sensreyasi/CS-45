from dataclasses import dataclass
from typing import Protocol


class DatasetVersionError(Exception):
    """Raised when dataset version detection fails."""

    pass


@dataclass(frozen=True)
class StoredDatasetVersion:
    version: int
    checksum_sha256: str


@dataclass(frozen=True)
class VersionDecision:
    action: str
    version: int
    duplicate: bool
    checksum_sha256: str


class DatasetVersionRepository(Protocol):
    """
    Repository contract.

    Mayur's PostgreSQL implementation can satisfy
    this interface later.
    """

    def get_versions(
        self,
        dataset_key: str,
    ) -> list[StoredDatasetVersion]:
        ...


def normalise_dataset_key(
    dataset_name: str,
) -> str:
    cleaned = " ".join(
        dataset_name.strip().lower().split()
    )

    if not cleaned:
        raise DatasetVersionError(
            "Dataset name cannot be empty."
        )

    return cleaned


def normalise_checksum(
    checksum_sha256: str,
) -> str:
    cleaned = checksum_sha256.strip().lower()

    if len(cleaned) != 64:
        raise DatasetVersionError(
            "SHA-256 checksum must contain "
            "exactly 64 characters."
        )

    try:
        int(cleaned, 16)
    except ValueError as exc:
        raise DatasetVersionError(
            "SHA-256 checksum must be hexadecimal."
        ) from exc

    return cleaned


def decide_dataset_version(
    repository: DatasetVersionRepository,
    dataset_name: str,
    checksum_sha256: str,
) -> VersionDecision:
    """
    Determine whether an upload is:

    - a new dataset,
    - a duplicate file, or
    - a new dataset version.
    """

    dataset_key = normalise_dataset_key(
        dataset_name
    )

    checksum = normalise_checksum(
        checksum_sha256
    )

    versions = repository.get_versions(
        dataset_key
    )

    if not versions:
        return VersionDecision(
            action="new_dataset",
            version=1,
            duplicate=False,
            checksum_sha256=checksum,
        )

    for stored_version in versions:
        stored_checksum = normalise_checksum(
            stored_version.checksum_sha256
        )

        if stored_checksum == checksum:
            return VersionDecision(
                action="duplicate",
                version=stored_version.version,
                duplicate=True,
                checksum_sha256=checksum,
            )

    latest_version = max(
        item.version
        for item in versions
    )

    return VersionDecision(
        action="new_version",
        version=latest_version + 1,
        duplicate=False,
        checksum_sha256=checksum,
    )


class InMemoryDatasetVersionRepository:
    """
    Temporary repository for isolated development
    and tests until the PostgreSQL version repository
    is available.
    """

    def __init__(self):
        self._datasets: dict[
            str,
            list[StoredDatasetVersion],
        ] = {}

    def get_versions(
        self,
        dataset_key: str,
    ) -> list[StoredDatasetVersion]:
        return list(
            self._datasets.get(
                dataset_key,
                []
            )
        )

    def add_version(
        self,
        dataset_name: str,
        version: int,
        checksum_sha256: str,
    ) -> None:
        if version < 1:
            raise DatasetVersionError(
                "Dataset version must be "
                "greater than zero."
            )

        dataset_key = normalise_dataset_key(
            dataset_name
        )

        checksum = normalise_checksum(
            checksum_sha256
        )

        self._datasets.setdefault(
            dataset_key,
            [],
        ).append(
            StoredDatasetVersion(
                version=version,
                checksum_sha256=checksum,
            )
        )

