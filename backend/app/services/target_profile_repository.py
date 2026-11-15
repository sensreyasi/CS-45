"""Database access for target profiles and immutable versions.

The caller owns transaction commit and rollback.
Authorization is applied separately by the API/service adapter.
Do not expose this repository directly as an authenticated API dependency.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.database_models import (
    IngestionJob,
    TargetProfileModel,
    TargetProfileVersionModel,
)


class TargetProfileUnavailableError(ValueError):
    """The requested profile or version does not exist."""


class TargetProfileInactiveError(ValueError):
    """The selected profile or version cannot accept new jobs."""


class TargetProfileIntegrityError(ValueError):
    """Stored profile references are inconsistent."""


def _identifier(value: UUID | str) -> str:
    """Normalize identifiers for the existing string UUID models."""
    return str(UUID(str(value)))


class TargetProfileRepository:
    """Storage operations without implicit commits."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def get_profile(
        self,
        profile_id: UUID | str,
    ) -> TargetProfileModel | None:
        return self.session.get(
            TargetProfileModel,
            _identifier(profile_id),
        )

    def get_version(
        self,
        version_id: UUID | str,
    ) -> TargetProfileVersionModel | None:
        return self.session.get(
            TargetProfileVersionModel,
            _identifier(version_id),
        )

    def list_profiles(
        self,
        *,
        created_by: str,
        limit: int = 100,
        offset: int = 0,
    ) -> list[TargetProfileModel]:
        """Return a bounded creator-scoped storage query.

        The API adapter must establish the appropriate visibility policy.
        """
        if not created_by.strip():
            raise ValueError("created_by must not be blank")
        if not 1 <= limit <= 200 or offset < 0:
            raise ValueError("Invalid pagination")

        statement = (
            select(TargetProfileModel)
            .where(TargetProfileModel.created_by == created_by)
            .order_by(
                TargetProfileModel.created_at,
                TargetProfileModel.id,
            )
            .limit(limit)
            .offset(offset)
        )
        return list(self.session.scalars(statement))

    def list_versions(
        self,
        profile_id: UUID | str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[TargetProfileVersionModel]:
        if not 1 <= limit <= 200 or offset < 0:
            raise ValueError("Invalid pagination")

        statement = (
            select(TargetProfileVersionModel)
            .where(
                TargetProfileVersionModel.profile_id
                == _identifier(profile_id)
            )
            .order_by(TargetProfileVersionModel.version)
            .limit(limit)
            .offset(offset)
        )
        return list(self.session.scalars(statement))

    def resolve_active_version(
        self,
        version_id: UUID | str,
    ) -> TargetProfileVersionModel:
        """Resolve an active version for a new upload.

        Older active versions remain selectable. Historical retry lookup
        uses get_job_version instead and does not require active status.
        """
        version = self.get_version(version_id)
        if version is None:
            raise TargetProfileUnavailableError(
                "Target profile version is unavailable"
            )

        profile = self.get_profile(version.profile_id)
        if profile is None:
            raise TargetProfileIntegrityError(
                "Target profile version has no parent profile"
            )

        if not profile.is_active or not version.is_active:
            raise TargetProfileInactiveError(
                "Target profile or version is inactive"
            )

        if profile.active_version_id is not None:
            selected = self.get_version(profile.active_version_id)
            if (
                selected is None
                or selected.profile_id != profile.id
            ):
                raise TargetProfileIntegrityError(
                    "Active version belongs to an invalid profile"
                )

        return version

    def get_job_version(
        self,
        job_id: UUID | str,
    ) -> TargetProfileVersionModel:
        """Read the exact pinned version, including inactive versions.

        The caller must authorize access to the job first.
        This method never substitutes the latest profile version.
        """
        job = self.session.get(
            IngestionJob,
            _identifier(job_id),
        )
        if job is None:
            raise TargetProfileUnavailableError(
                "Ingestion job is unavailable"
            )

        if job.target_profile_version_id is None:
            raise TargetProfileUnavailableError(
                "Ingestion job has no target profile version"
            )

        version = self.get_version(job.target_profile_version_id)
        if version is None:
            raise TargetProfileIntegrityError(
                "Pinned target profile version is unavailable"
            )

        return version


    def bind_job_version(
        self,
        job_id: UUID | str,
        version_id: UUID | str,
    ) -> TargetProfileVersionModel:
        """Pin a version without committing.

        The caller must authorize the job and selected profile first.
        Initial binding is allowed only before a job is queued.
        Repeated binding to the same version preserves historical access.
        """
        requested_id = _identifier(version_id)

        statement = (
            select(IngestionJob)
            .where(IngestionJob.job_id == _identifier(job_id))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        job = self.session.scalar(statement)

        if job is None:
            raise TargetProfileUnavailableError(
                "Ingestion job is unavailable"
            )

        if job.target_profile_version_id is not None:
            if job.target_profile_version_id != requested_id:
                raise TargetProfileIntegrityError(
                    "An ingestion job cannot change its pinned profile version"
                )
            return self.get_job_version(job.job_id)

        if job.status != "received":
            raise TargetProfileIntegrityError(
                "Initial profile selection must occur before queuing"
            )

        version = self.resolve_active_version(requested_id)
        job.target_profile_version_id = version.id
        self.session.flush()

        return version
