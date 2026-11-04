"""Adapters between the frozen Sreya API contract and Mayur's DB repository.

Imports of the concrete repository are intentionally deferred until runtime so
this branch stays independently testable while the database branch is merged.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.schemas.target_profile import (
    TargetProfile,
    TargetProfileVersion,
)
from app.services.target_profile_contract import (
    TargetProfileInactiveError,
    TargetProfileNotFoundError,
    TargetProfilePersistenceError,
)


class TargetProfileRepositoryUnavailableError(RuntimeError):
    """Concrete target-profile repository is not present in this branch."""


class SqlAlchemyTargetProfileAdapter:
    """Expose Mayur's repository through Sreya's stable API contract."""

    def __init__(self, session: Session) -> None:
        try:
            from app.services.target_profile_repository import (
                TargetProfileInactiveError as RepositoryInactiveError,
                TargetProfileIntegrityError as RepositoryIntegrityError,
                TargetProfileRepository,
                TargetProfileUnavailableError as RepositoryUnavailableError,
            )
        except ModuleNotFoundError as error:
            raise TargetProfileRepositoryUnavailableError(
                "Target profile repository is unavailable"
            ) from error

        self._repository = TargetProfileRepository(session)
        self._repository_inactive_error = RepositoryInactiveError
        self._repository_integrity_error = RepositoryIntegrityError
        self._repository_unavailable_error = RepositoryUnavailableError

    @staticmethod
    def _profile(model: Any) -> TargetProfile:
        return TargetProfile(
            id=UUID(str(model.id)),
            name=model.name,
            description=model.description,
            active_version_id=(
                UUID(str(model.active_version_id))
                if model.active_version_id is not None
                else None
            ),
            is_active=bool(model.is_active),
            created_by=model.created_by,
            created_at=model.created_at,
        )

    @staticmethod
    def _version(model: Any) -> TargetProfileVersion:
        return TargetProfileVersion(
            id=UUID(str(model.id)),
            profile_id=UUID(str(model.profile_id)),
            version=model.version,
            fields=model.fields,
            mappings=model.mappings or [],
            is_active=bool(model.is_active),
            created_by=model.created_by,
            created_at=model.created_at,
        )

    def list_accessible_profiles(
        self,
        principal_sub: str,
    ) -> list[TargetProfile]:
        rows = self._repository.list_profiles(
            created_by=principal_sub,
            limit=200,
            offset=0,
        )
        return [
            self._profile(row)
            for row in rows
            if row.is_active
        ]

    def get_profile(
        self,
        principal_sub: str,
        profile_id: UUID,
    ) -> TargetProfile | None:
        row = self._repository.get_profile(profile_id)
        if row is None or row.created_by != principal_sub:
            return None
        return self._profile(row)

    def list_profile_versions(
        self,
        principal_sub: str,
        profile_id: UUID,
    ) -> list[TargetProfileVersion] | None:
        profile = self._repository.get_profile(profile_id)
        if profile is None or profile.created_by != principal_sub:
            return None

        return [
            self._version(row)
            for row in self._repository.list_versions(
                profile_id,
                limit=200,
                offset=0,
            )
        ]

    def resolve_active_version_for_upload(
        self,
        principal_sub: str,
        target_profile_version_id: UUID,
    ) -> TargetProfileVersion:
        try:
            row = self._repository.resolve_active_version(
                target_profile_version_id
            )
        except self._repository_unavailable_error as error:
            raise TargetProfileNotFoundError(
                "Target profile not found"
            ) from error
        except self._repository_inactive_error as error:
            raise TargetProfileInactiveError(
                "Target profile is inactive"
            ) from error
        except self._repository_integrity_error as error:
            raise TargetProfilePersistenceError(
                "Target profile integrity check failed"
            ) from error

        profile = self._repository.get_profile(row.profile_id)
        if profile is None or profile.created_by != principal_sub:
            raise TargetProfileNotFoundError(
                "Target profile not found"
            )

        return self._version(row)

    def bind_job_version(
        self,
        job_id: UUID | str,
        target_profile_version_id: UUID | str,
    ) -> None:
        try:
            self._repository.bind_job_version(
                job_id,
                target_profile_version_id,
            )
        except self._repository_unavailable_error as error:
            raise TargetProfileNotFoundError(
                "Target profile or ingestion job not found"
            ) from error
        except self._repository_inactive_error as error:
            raise TargetProfileInactiveError(
                "Target profile is inactive"
            ) from error
        except self._repository_integrity_error as error:
            raise TargetProfilePersistenceError(
                "Target profile version could not be pinned"
            ) from error


def build_target_profile_adapter(
    session: Session,
) -> SqlAlchemyTargetProfileAdapter:
    return SqlAlchemyTargetProfileAdapter(session)
