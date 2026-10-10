"""Week 10 target-profile service interfaces.

The API layer depends on these protocols while the Week 10 database,
repository, typed mapping and persistence stories are integrated.
"""

from typing import Protocol
from uuid import UUID

from app.schemas.target_profile import (
    TargetProfile,
    TargetProfileVersion,
    TypedTargetRecord,
)


class TargetProfileNotFoundError(RuntimeError):
    """Raised when a target profile/version is unavailable or inaccessible."""


class TargetProfileInactiveError(RuntimeError):
    """Raised when an inactive target-profile version is selected by a new job."""


class TargetProfileReader(Protocol):
    """Read accessible target profiles and immutable versions."""

    def list_accessible_profiles(
        self,
        principal_sub: str,
    ) -> list[TargetProfile]:
        """Return target profiles visible to one authenticated subject."""
        ...

    def get_profile(
        self,
        principal_sub: str,
        profile_id: UUID,
    ) -> TargetProfile | None:
        """Return one accessible target profile or None."""
        ...

    def list_profile_versions(
        self,
        principal_sub: str,
        profile_id: UUID,
    ) -> list[TargetProfileVersion] | None:
        """Return versions or None when the profile is inaccessible."""
        ...

    def resolve_active_version_for_upload(
        self,
        principal_sub: str,
        target_profile_version_id: UUID,
    ) -> TargetProfileVersion:
        """Resolve an active immutable version for a new upload."""
        ...


class TargetRecordReader(Protocol):
    """Read dataset-scoped typed results for completed ingestion jobs."""

    def list_job_target_records(
        self,
        principal_sub: str,
        job_id: UUID,
    ) -> list[TypedTargetRecord] | None:
        """Return visible target records or None for an inaccessible job."""
        ...
