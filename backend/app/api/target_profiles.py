# FastAPI intentionally uses dependency calls in parameter defaults.
# ruff: noqa: B008

"""Target-profile production APIs backed by the concrete repository when present."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.auth.authorization_contract import Principal
from app.auth.security import get_current_principal
from app.database.connection import get_db
from app.schemas.target_profile import (
    TargetProfile,
    TargetProfileListResponse,
    TargetProfileVersionListResponse,
    TargetRecordListResponse,
)
from app.services.target_profile_contract import (
    TargetProfileReader,
    TargetRecordPageReader,
)
from app.services.target_profile_repository_adapter import (
    TargetProfileRepositoryUnavailableError,
    build_target_profile_adapter,
)

router = APIRouter(tags=["target-profiles"])


def get_target_profile_principal(
    principal: Principal = Depends(get_current_principal),
) -> Principal:
    """Reuse the verified application principal."""
    return principal


def get_target_profile_reader(
    database_session: Session = Depends(get_db),
) -> TargetProfileReader:
    """Build the repository adapter once Mayur's DB layer is present."""
    try:
        return build_target_profile_adapter(database_session)
    except TargetProfileRepositoryUnavailableError as error:
        raise HTTPException(
            status_code=503,
            detail="Target profile repository is unavailable",
        ) from error


def get_target_record_reader(
    database_session: Session = Depends(get_db),
) -> TargetRecordPageReader:
    """Use the authorized bounded scientific reader when available."""
    try:
        from app.services.scientific_result_reader import (
            ScientificResultReader,
        )
    except ModuleNotFoundError as error:
        raise HTTPException(
            status_code=503,
            detail="Target record repository is unavailable",
        ) from error

    return ScientificResultReader(database_session)


@router.get(
    "/api/v1/target-profiles",
    response_model=TargetProfileListResponse,
    summary="List accessible target profiles",
    responses={
        401: {"description": "Authentication required"},
        503: {"description": "Target profile repository is unavailable"},
    },
)
def list_target_profiles(
    principal: Principal = Depends(get_target_profile_principal),
    reader: TargetProfileReader = Depends(get_target_profile_reader),
) -> TargetProfileListResponse:
    return TargetProfileListResponse(
        profiles=reader.list_accessible_profiles(principal.sub)
    )


@router.get(
    "/api/v1/target-profiles/{profile_id}",
    response_model=TargetProfile,
    summary="Retrieve one target profile",
    responses={
        401: {"description": "Authentication required"},
        404: {"description": "Target profile missing or inaccessible"},
        503: {"description": "Target profile repository is unavailable"},
    },
)
def get_target_profile(
    profile_id: UUID,
    principal: Principal = Depends(get_target_profile_principal),
    reader: TargetProfileReader = Depends(get_target_profile_reader),
) -> TargetProfile:
    profile = reader.get_profile(principal.sub, profile_id)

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
        401: {"description": "Authentication required"},
        404: {"description": "Target profile missing or inaccessible"},
        503: {"description": "Target profile repository is unavailable"},
    },
)
def list_target_profile_versions(
    profile_id: UUID,
    principal: Principal = Depends(get_target_profile_principal),
    reader: TargetProfileReader = Depends(get_target_profile_reader),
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

    return TargetProfileVersionListResponse(versions=versions)


@router.get(
    "/api/v1/ingestions/{job_id}/target-records",
    response_model=TargetRecordListResponse,
    summary="Retrieve paginated typed target records for an ingestion job",
    responses={
        401: {"description": "Authentication required"},
        403: {"description": "Insufficient dataset access"},
        404: {"description": "Ingestion job missing or inaccessible"},
        409: {"description": "Typed target records are unavailable"},
        422: {"description": "Invalid pagination parameters"},
        503: {"description": "Target record repository is unavailable"},
    },
)
def list_ingestion_target_records(
    job_id: UUID,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_target_profile_principal),
    reader: TargetRecordPageReader = Depends(get_target_record_reader),
) -> TargetRecordListResponse:
    try:
        page = reader.get_page(
            principal,
            job_id,
            limit=limit,
            offset=offset,
        )
    except ValueError as error:
        raise HTTPException(
            status_code=409,
            detail="Typed target records are unavailable",
        ) from error

    if isinstance(page, TargetRecordListResponse):
        return page

    return TargetRecordListResponse.model_validate(page)
