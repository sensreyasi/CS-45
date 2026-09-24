"""W8-01 mockable identity and API authorization integration contract.

This module does not decode JWTs or implement database-backed policy.
Those responsibilities belong to the Week 8 authentication and
persistence owners.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal, Protocol, TypeVar

from fastapi import HTTPException

Role = Literal["ADMIN", "VIEWER"]
Job = TypeVar("Job")


@dataclass(frozen=True)
class Principal:
    """Identity constructed only after successful JWT verification."""

    sub: str
    role: Role

    @classmethod
    def from_verified_claims(
        cls, claims: Mapping[str, object]
    ) -> "Principal":
        """Validate the application fields of already-verified claims."""
        sub = claims.get("sub")
        role = claims.get("role")

        if (
            not isinstance(sub, str)
            or not sub
            or sub != sub.strip()
        ):
            raise ValueError("Invalid subject claim")

        if not isinstance(role, str) or role not in (
            "ADMIN",
            "VIEWER",
        ):
            raise ValueError("Invalid role claim")

        return cls(sub=sub, role=role)


class DatasetScopeReader(Protocol):
    """Repository interface; W8-02 supplies the database implementation."""

    def get_dataset_owner_sub(self, dataset_id: int) -> str | None:
        """Return the owner of an existing dataset, if established."""
        ...

    def has_dataset_read_grant(
        self, dataset_id: int, subject: str
    ) -> bool:
        """Return whether this subject has an explicit read grant."""
        ...

    def get_job_dataset_id(self, job_id: str) -> int | None:
        """Return the job's dataset ID, or None when the job is absent."""
        ...


class AuthorizationPort(Protocol):
    """Resource-policy interface; W8-03 supplies the implementation."""

    def require_dataset_read(
        self, principal: Principal, dataset_id: int
    ) -> None:
        """Allow dataset read or raise the agreed 404 response."""
        ...

    def require_job_read(
        self, principal: Principal, job_id: str
    ) -> int:
        """Authorize job read and return its dataset ID, or raise 404."""
        ...


def load_job_after_authorization(
    *,
    principal: Principal,
    job_id: str,
    authorization: AuthorizationPort,
    load_job: Callable[[str], Job | None],
    admin_only: bool = False,
) -> Job:
    """API seam: check role and job scope before loading job data.

    Use admin_only=True for retry/recovery and False for status/rejections.
    The provided authorization port must resolve the job's dataset and
    apply the shared policy; the API must not bypass it.
    """
    if admin_only and principal.role != "ADMIN":
        raise HTTPException(
            status_code=403,
            detail="Insufficient permissions",
        )

    authorization.require_job_read(principal, job_id)

    try:
        job = load_job(job_id)
    except ValueError:
        job = None

    if job is None:
        raise HTTPException(
            status_code=404,
            detail="Ingestion job not found",
        )

    return job
