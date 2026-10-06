# FastAPI intentionally uses dependency calls in parameter defaults.
# ruff: noqa: B008

"""Mock-backable Week 9 schema-configuration API contract.

The router uses the production SQLAlchemy repository and the
schema-driven sample-validation service.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth.authorization_contract import Principal
from app.auth.schema_configuration_policy import require_admin
from app.auth.security import get_current_principal
from app.database.connection import get_db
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
from app.services.schema_configuration_repository import (
    SqlAlchemySchemaConfigurationRepository,
)
from app.services.schema_configuration_validator import (
    SchemaConfigurationSampleValidator,
)

router = APIRouter(
    prefix="/api/v1/schema-configurations",
    tags=["schema-configurations"],
)


def get_schema_contract_principal(
    principal: Principal = Depends(get_current_principal),
) -> Principal:
    """Reuse the verified Week 8 principal."""
    return principal


def get_admin_schema_principal(
    principal: Principal = Depends(get_schema_contract_principal),
) -> Principal:
    """Require ADMIN before resolving protected dependencies."""
    require_admin(principal)
    return principal


def get_schema_configuration_repository(
    database_session: Session = Depends(get_db),
) -> SqlAlchemySchemaConfigurationRepository:
    """Provide the production schema repository."""
    return SqlAlchemySchemaConfigurationRepository(
        database_session
    )


def get_schema_configuration_reader(
    repository: SqlAlchemySchemaConfigurationRepository = Depends(
        get_schema_configuration_repository
    ),
) -> SchemaConfigurationReader:
    """Provide the production schema reader."""
    return repository


def get_schema_configuration_writer(
    repository: SqlAlchemySchemaConfigurationRepository = Depends(
        get_schema_configuration_repository
    ),
) -> SchemaConfigurationWriter:
    """Provide the production schema writer."""
    return repository


def get_schema_configuration_validator(
    repository: SqlAlchemySchemaConfigurationRepository = Depends(
        get_schema_configuration_repository
    ),
) -> SchemaConfigurationValidator:
    """Provide production sample validation."""
    return SchemaConfigurationSampleValidator(
        repository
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
        get_admin_schema_principal
    ),
    writer: SchemaConfigurationWriter = Depends(
        get_schema_configuration_writer
    ),
) -> SchemaConfiguration:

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
        get_admin_schema_principal
    ),
    writer: SchemaConfigurationWriter = Depends(
        get_schema_configuration_writer
    ),
) -> SchemaConfigurationVersion:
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
    get_admin_schema_principal
    ),

    validator: SchemaConfigurationValidator = Depends(
        get_schema_configuration_validator
    ),
) -> ValidateSchemaSampleResponse:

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