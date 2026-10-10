# FastAPI intentionally uses dependency calls in parameter defaults.
# ruff: noqa: B008

"""Week 10 target-profile production API contract.

The routes are mounted in the production application now. Repository-backed
dependencies are deliberately injected through protocols so Mayur/Diksha's
Week 10 persistence and authorization integration can replace the temporary
safe-unavailable dependency without changing the public API.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.auth.authorization_contract import Principal
from app.auth.security import get_current_principal
from app.schemas.target_profile import (
    TargetProfile,
    TargetProfileListResponse,
    TargetProfileVersionListResponse,
    TargetRecordListResponse,
)
from app.services.target_profile_contract import (
    TargetProfileReader,
    TargetRecordReader,
)

router = APIRouter(
    tags=["target-profiles"],
)


def get_target_profile_principal(
    principal: Principal = Depends(
        get_current_principal
    ),
) -> Principal:
    """Reuse the verified application principal."""
    return principal


def get_target_profile_reader() -> TargetProfileReader:
    """Fail safely until the Week 10 repository adapter is integrated."""
    raise HTTPException(
        status_code=503,
        detail="Target profile repository is unavailable",
    )


def get_target_record_reader() -> TargetRecordReader:
    """Fail safely until typed target persistence is integrated."""
    raise HTTPException(
        status_code=503,
        detail="Target record repository is unavailable",
    )


@router.get(
    "/api/v1/target-profiles",
    response_model=TargetProfileListResponse,
    summary="List accessible target profiles",
    responses={
        401: {
            "description": "Authentication required"
        },
        503: {
            "description": (
                "Target profile repository is unavailable"
            )
        },
    },
)
def list_target_profiles(
    principal: Principal = Depends(
        get_target_profile_principal
    ),
    reader: TargetProfileReader = Depends(
        get_target_profile_reader
    ),
) -> TargetProfileListResponse:
    return TargetProfileListResponse(
        profiles=reader.list_accessible_profiles(
            principal.sub
        )
    )


@router.get(
    "/api/v1/target-profiles/{profile_id}",
    response_model=TargetProfile,
    summary="Retrieve one target profile",
    responses={
        401: {
            "description": "Authentication required"
        },
        404: {
            "description": (
                "Target profile missing or inaccessible"
            )
        },
        503: {
            "description": (
                "Target profile repository is unavailable"
            )
        },
    },
)
def get_target_profile(
    profile_id: UUID,
    principal: Principal = Depends(
        get_target_profile_principal
    ),
    reader: TargetProfileReader = Depends(
        get_target_profile_reader
    ),
) -> TargetProfile:
    profile = reader.get_profile(
        principal.sub,
        profile_id,
    )

    if profile is None:
        raise HTTPException(
            status_code=404,
            detail="Target profile not found",
        )

    return profile


@router.get(
    "/api/v1/target-profiles/{profile_id}/versions",
    response_model=TargetProfileVersionListResponse,
    summary="List immutable target-profile versions",
    responses={
        401: {
            "description": "Authentication required"
        },
        404: {
            "description": (
                "Target profile missing or inaccessible"
            )
        },
        503: {
            "description": (
                "Target profile repository is unavailable"
            )
        },
    },
)
def list_target_profile_versions(
    profile_id: UUID,
    principal: Principal = Depends(
        get_target_profile_principal
    ),
    reader: TargetProfileReader = Depends(
        get_target_profile_reader
    ),
) -> TargetProfileVersionListResponse:
    versions = reader.list_profile_versions(
        principal.sub,
        profile_id,
    )

    if versions is None:
        raise HTTPException(
            status_code=404,
            detail="Target profile not found",
        )

    return TargetProfileVersionListResponse(
        versions=versions
    )


@router.get(
    "/api/v1/ingestions/{job_id}/target-records",
    response_model=TargetRecordListResponse,
    summary="Retrieve typed target records for an ingestion job",
    responses={
        401: {
            "description": "Authentication required"
        },
        404: {
            "description": (
                "Ingestion job missing or inaccessible"
            )
        },
        503: {
            "description": (
                "Target record repository is unavailable"
            )
        },
    },
)
def list_ingestion_target_records(
    job_id: UUID,
    principal: Principal = Depends(
        get_target_profile_principal
    ),
    reader: TargetRecordReader = Depends(
        get_target_record_reader
    ),
) -> TargetRecordListResponse:
    records = reader.list_job_target_records(
        principal.sub,
        job_id,
    )

    if records is None:
        raise HTTPException(
            status_code=404,
            detail="Ingestion job not found",
        )

    return TargetRecordListResponse(
        job_id=job_id,
        records=records,
    )
