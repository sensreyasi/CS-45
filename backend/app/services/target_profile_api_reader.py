"""Authenticated adapter for target-profile API reads."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.authorization_contract import Principal
from app.models.database_models import TargetProfileModel
from app.schemas.target_profile import TargetProfile, TargetProfileVersion
from app.services.target_profile_contract import (
    TargetProfileInactiveError,
    TargetProfileNotFoundError,
)
from app.services.target_profile_repository import (
    TargetProfileInactiveError as RepositoryInactiveError,
)
from app.services.target_profile_repository import (
    TargetProfileRepository,
    TargetProfileUnavailableError,
)


class TargetProfileApiReader:
    """Apply verified-principal visibility before exposing stored profiles."""

    def __init__(self, session: Session, principal: Principal):
        self.session = session
        self.principal = principal
        self.repository = TargetProfileRepository(session)

    def _check_subject(self, principal_sub: str) -> None:
        if (
            principal_sub != self.principal.sub
            or self.principal.role not in ("ADMIN", "VIEWER")
        ):
            raise HTTPException(
                status_code=403,
                detail="Insufficient permissions",
            )

    def _visible_profile(self, profile_id):
        profile = self.repository.get_profile(profile_id)
        if profile is None:
            return None
        if (
            self.principal.role != "ADMIN"
            and profile.created_by != self.principal.sub
        ):
            return None
        return profile

    @staticmethod
    def _resource(model, schema):
        return schema.model_validate({
            name: getattr(model, name)
            for name in schema.model_fields
        })

    def list_accessible_profiles(self, principal_sub: str):
        self._check_subject(principal_sub)
        statement = select(TargetProfileModel)
        if self.principal.role != "ADMIN":
            statement = statement.where(
                TargetProfileModel.created_by == self.principal.sub
            )
        statement = statement.order_by(
            TargetProfileModel.created_at,
            TargetProfileModel.id,
        )
        return [
            self._resource(profile, TargetProfile)
            for profile in self.session.scalars(statement)
        ]

    def get_profile(self, principal_sub: str, profile_id: UUID):
        self._check_subject(principal_sub)
        profile = self._visible_profile(profile_id)
        if profile is None:
            return None
        return self._resource(profile, TargetProfile)

    def list_profile_versions(self, principal_sub: str, profile_id: UUID):
        self._check_subject(principal_sub)
        if self._visible_profile(profile_id) is None:
            return None

        versions = []
        offset = 0
        while True:
            batch = self.repository.list_versions(
                profile_id, limit=200, offset=offset
            )
            versions.extend(
                self._resource(version, TargetProfileVersion)
                for version in batch
            )
            if len(batch) < 200:
                return versions
            offset += len(batch)

    def resolve_active_version_for_upload(
        self, principal_sub: str, target_profile_version_id: UUID,
    ):
        self._check_subject(principal_sub)
        version = self.repository.get_version(target_profile_version_id)
        if (
            version is None
            or self._visible_profile(version.profile_id) is None
        ):
            raise TargetProfileNotFoundError("Target profile not found")

        try:
            version = self.repository.resolve_active_version(
                target_profile_version_id
            )
        except TargetProfileUnavailableError as exc:
            raise TargetProfileNotFoundError(
                "Target profile not found"
            ) from exc
        except RepositoryInactiveError as exc:
            raise TargetProfileInactiveError(
                "Target profile is inactive"
            ) from exc

        return self._resource(version, TargetProfileVersion)
