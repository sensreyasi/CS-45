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
from app.services.schema_configuration_audit_service import (
    SCHEMA_CONFIGURATION_ACTIVATED,
    SCHEMA_CONFIGURATION_CREATED,
    SCHEMA_CONFIGURATION_DEACTIVATED,
    SCHEMA_CONFIGURATION_SAMPLE_VALIDATED,
    SCHEMA_CONFIGURATION_VERSION_CREATED,
    emit_schema_configuration_audit_event,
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
    database_session: Session = Depends(get_db),
) -> SchemaConfiguration:

    try:
        configuration = writer.create_configuration(
            principal.sub,
            request,
        )
    except SchemaConfigurationConflictError as error:
        raise HTTPException(
            status_code=409,
            detail="Schema configuration already exists",
        ) from error

    emit_schema_configuration_audit_event(
        database_session=database_session,
        action=SCHEMA_CONFIGURATION_CREATED,
        actor=principal.sub,
        configuration_id=configuration.id,
        configuration_version_id=(
            configuration.active_version_id
        ),
        event_details={
            "configuration_name": configuration.name,
            "source_format": request.format,
        },
    )

    return configuration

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
    database_session: Session = Depends(get_db),
) -> SchemaConfigurationVersion:
    try:
        version = writer.create_version(
            principal.sub,
            configuration_id,
            request,
        )
    except SchemaConfigurationNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail="Schema configuration not found",
        ) from error

    emit_schema_configuration_audit_event(
        database_session=database_session,
        action=(
            SCHEMA_CONFIGURATION_VERSION_CREATED
        ),
        actor=principal.sub,
        configuration_id=configuration_id,
        configuration_version_id=version.id,
        event_details={
            "source_format": request.format,
        },
    )

    return version

def _set_schema_configuration_active(
    *,
    configuration_id: UUID,
    is_active: bool,
    action: str,
    principal: Principal,
    writer: SchemaConfigurationWriter,
    database_session: Session,
) -> SchemaConfiguration:
    try:
        configuration = (
            writer.set_configuration_active(
                principal.sub,
                configuration_id,
                is_active=is_active,
            )
        )
    except SchemaConfigurationNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail="Schema configuration not found",
        ) from error

    emit_schema_configuration_audit_event(
        database_session=database_session,
        action=action,
        actor=principal.sub,
        configuration_id=configuration_id,
        configuration_version_id=(
            configuration.active_version_id
        ),
        event_details={
            "is_active": is_active,
        },
    )

    return configuration


@router.post(
    "/{configuration_id}/activate",
    response_model=SchemaConfiguration,
    summary="Activate a schema configuration",
    responses={
        403: {
            "description": "ADMIN role required"
        },
        404: {
            "description": (
                "Schema configuration not found"
            )
        },
    },
)
def activate_schema_configuration(
    configuration_id: UUID,
    principal: Principal = Depends(
        get_admin_schema_principal
    ),
    writer: SchemaConfigurationWriter = Depends(
        get_schema_configuration_writer
    ),
    database_session: Session = Depends(get_db),
) -> SchemaConfiguration:
    return _set_schema_configuration_active(
        configuration_id=configuration_id,
        is_active=True,
        action=SCHEMA_CONFIGURATION_ACTIVATED,
        principal=principal,
        writer=writer,
        database_session=database_session,
    )


@router.post(
    "/{configuration_id}/deactivate",
    response_model=SchemaConfiguration,
    summary="Deactivate a schema configuration",
    responses={
        403: {
            "description": "ADMIN role required"
        },
        404: {
            "description": (
                "Schema configuration not found"
            )
        },
    },
)
def deactivate_schema_configuration(
    configuration_id: UUID,
    principal: Principal = Depends(
        get_admin_schema_principal
    ),
    writer: SchemaConfigurationWriter = Depends(
        get_schema_configuration_writer
    ),
    database_session: Session = Depends(get_db),
) -> SchemaConfiguration:
    return _set_schema_configuration_active(
        configuration_id=configuration_id,
        is_active=False,
        action=SCHEMA_CONFIGURATION_DEACTIVATED,
        principal=principal,
        writer=writer,
        database_session=database_session,
    )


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
    database_session: Session = Depends(get_db),
) -> ValidateSchemaSampleResponse:

    try:
        result = validator.validate_sample(
            principal.sub,
            configuration_id,
            request,
        )
    except SchemaConfigurationNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail="Schema configuration not found",
        ) from error

    emit_schema_configuration_audit_event(
        database_session=database_session,
        action=(
            SCHEMA_CONFIGURATION_SAMPLE_VALIDATED
        ),
        actor=principal.sub,
        configuration_id=configuration_id,
        event_details={
            "valid": result.valid,
            "accepted_records": (
                result.accepted_records
            ),
            "rejected_records": (
                result.rejected_records
            ),
        },
    )

    return result
