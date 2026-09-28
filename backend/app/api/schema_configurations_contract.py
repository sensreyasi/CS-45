# FastAPI intentionally uses dependency calls in parameter defaults.
# ruff: noqa: B008

"""Mock-backable Week 9 schema-configuration API contract.

The router is intentionally not mounted in the production application yet.
Week 9 integration can wire concrete database-backed dependencies after the
Week 8 baseline is stable.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.auth.authorization_contract import Principal
from app.schemas.schema_configuration import (
    CreateSchemaConfigurationRequest,
    CreateSchemaConfigurationVersionRequest,
    SchemaConfiguration,
    SchemaConfigurationListResponse,
    SchemaConfigurationVersion,
    ValidateSchemaSampleRequest,
    ValidateSchemaSampleResponse,
)
from app.services.schema_configuration_contract import (
    SchemaConfigurationConflictError,
    SchemaConfigurationNotFoundError,
    SchemaConfigurationReader,
    SchemaConfigurationValidator,
    SchemaConfigurationWriter,
)

router = APIRouter(
    prefix="/api/v1/schema-configurations",
    tags=["schema-configurations"],
)


def get_schema_contract_principal() -> Principal:
    """Integration seam for the existing verified Week 8 principal."""

    raise HTTPException(
        status_code=503,
        detail=(
            "Schema configuration authentication "
            "integration is not configured"
        ),
    )


def get_schema_configuration_reader() -> SchemaConfigurationReader:
    """Integration seam for the future SQLAlchemy repository."""

    raise HTTPException(
        status_code=503,
        detail=(
            "Schema configuration repository "
            "is not configured"
        ),
    )


def get_schema_configuration_writer() -> SchemaConfigurationWriter:
    """Integration seam for the future SQLAlchemy writer."""

    raise HTTPException(
        status_code=503,
        detail=(
            "Schema configuration repository "
            "is not configured"
        ),
    )


def get_schema_configuration_validator() -> SchemaConfigurationValidator:
    """Integration seam for the future validation implementation."""

    raise HTTPException(
        status_code=503,
        detail=(
            "Schema configuration validator "
            "is not configured"
        ),
    )


def _require_admin(
    principal: Principal,
) -> None:
    if principal.role != "ADMIN":
        raise HTTPException(
            status_code=403,
            detail="Insufficient permissions",
        )


@router.post(
    "",
    response_model=SchemaConfiguration,
    status_code=201,
    summary="Create a schema configuration",
    responses={
        403: {
            "description": "ADMIN role required"
        },
        409: {
            "description": (
                "Duplicate configuration name "
                "in the permitted scope"
            )
        },
        422: {
            "description": (
                "Invalid schema field or format definition"
            )
        },
    },
)
def create_schema_configuration(
    request: CreateSchemaConfigurationRequest,
    principal: Principal = Depends(
        get_schema_contract_principal
    ),
    writer: SchemaConfigurationWriter = Depends(
        get_schema_configuration_writer
    ),
) -> SchemaConfiguration:
    _require_admin(principal)

    try:
        return writer.create_configuration(
            principal.sub,
            request,
        )
    except SchemaConfigurationConflictError as error:
        raise HTTPException(
            status_code=409,
            detail="Schema configuration already exists",
        ) from error


@router.get(
    "",
    response_model=SchemaConfigurationListResponse,
    summary="List accessible schema configurations",
)
def list_schema_configurations(
    principal: Principal = Depends(
        get_schema_contract_principal
    ),
    reader: SchemaConfigurationReader = Depends(
        get_schema_configuration_reader
    ),
) -> SchemaConfigurationListResponse:
    return SchemaConfigurationListResponse(
        configurations=(
            reader.list_accessible_configurations(
                principal.sub
            )
        )
    )


@router.get(
    "/{configuration_id}",
    response_model=SchemaConfiguration,
    summary="Retrieve one schema configuration",
    responses={
        404: {
            "description": (
                "Configuration missing or inaccessible"
            )
        },
    },
)
def get_schema_configuration(
    configuration_id: UUID,
    principal: Principal = Depends(
        get_schema_contract_principal
    ),
    reader: SchemaConfigurationReader = Depends(
        get_schema_configuration_reader
    ),
) -> SchemaConfiguration:
    configuration = reader.get_configuration(
        principal.sub,
        configuration_id,
    )

    if configuration is None:
        raise HTTPException(
            status_code=404,
            detail="Schema configuration not found",
        )

    return configuration


@router.post(
    "/{configuration_id}/versions",
    response_model=SchemaConfigurationVersion,
    status_code=201,
    summary="Create an immutable schema configuration version",
    responses={
        403: {
            "description": "ADMIN role required"
        },
        404: {
            "description": (
                "Configuration missing or inaccessible"
            )
        },
        422: {
            "description": (
                "Invalid schema field or format definition"
            )
        },
    },
)
def create_schema_configuration_version(
    configuration_id: UUID,
    request: CreateSchemaConfigurationVersionRequest,
    principal: Principal = Depends(
        get_schema_contract_principal
    ),
    writer: SchemaConfigurationWriter = Depends(
        get_schema_configuration_writer
    ),
) -> SchemaConfigurationVersion:
    _require_admin(principal)

    try:
        return writer.create_version(
            principal.sub,
            configuration_id,
            request,
        )
    except SchemaConfigurationNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail="Schema configuration not found",
        ) from error


@router.post(
    "/{configuration_id}/validate-sample",
    response_model=ValidateSchemaSampleResponse,
    summary="Validate sample records against a configuration",
    responses={
        403: {
            "description": "ADMIN role required"
        },
        404: {
            "description": (
                "Configuration missing or inaccessible"
            )
        },
        422: {
            "description": (
                "Invalid sample or schema definition"
            )
        },
    },
)
def validate_schema_configuration_sample(
    configuration_id: UUID,
    request: ValidateSchemaSampleRequest,
    principal: Principal = Depends(
        get_schema_contract_principal
    ),
    validator: SchemaConfigurationValidator = Depends(
        get_schema_configuration_validator
    ),
) -> ValidateSchemaSampleResponse:
    _require_admin(principal)

    try:
        return validator.validate_sample(
            principal.sub,
            configuration_id,
            request,
        )
    except SchemaConfigurationNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail="Schema configuration not found",
        ) from error
