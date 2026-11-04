"""Target-profile service interfaces used by the API/integration layer."""

from typing import Protocol
from uuid import UUID

from app.auth.authorization_contract import Principal
from app.schemas.target_profile import (
    TargetProfile,
    TargetProfileVersion,
    TargetRecordListResponse,
)


class TargetProfileNotFoundError(RuntimeError):
    """Raised when a target profile/version is unavailable or inaccessible."""


class TargetProfileInactiveError(RuntimeError):
    """Raised when an inactive target-profile version is selected by a new job."""


class TargetProfilePersistenceError(RuntimeError):
    """Raised when immutable target-profile persistence cannot be completed."""


class TargetProfileReader(Protocol):
    """Read accessible target profiles and immutable versions."""

    def list_accessible_profiles(
        self,
        principal_sub: str,
    ) -> list[TargetProfile]:
        ...

    def get_profile(
        self,
        principal_sub: str,
        profile_id: UUID,
    ) -> TargetProfile | None:
        ...

    def list_profile_versions(
        self,
        principal_sub: str,
        profile_id: UUID,
    ) -> list[TargetProfileVersion] | None:
        ...

    def resolve_active_version_for_upload(
        self,
        principal_sub: str,
        target_profile_version_id: UUID,
    ) -> TargetProfileVersion:
        ...


class TargetProfileJobBinder(Protocol):
    """Pin one immutable target-profile version to a new ingestion job."""

    def bind_job_version(
        self,
        job_id: UUID | str,
        target_profile_version_id: UUID | str,
    ) -> None:
        ...


class TargetProfileUploadService(
    TargetProfileReader,
    TargetProfileJobBinder,
    Protocol,
):
    """Combined target-profile selector/persistence port used by uploads."""


class TargetRecordPageReader(Protocol):
    """Read one authorized bounded page of typed target records."""

    def get_page(
        self,
        principal: Principal,
        job_id: UUID | str,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> TargetRecordListResponse | dict:
        ...
