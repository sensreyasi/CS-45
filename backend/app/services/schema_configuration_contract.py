"""Week 9 schema-configuration service interfaces.

Persistence, authorization-aware repositories and validation engines implement
these protocols later. The contract layer remains database-independent.
"""

from typing import Protocol
from uuid import UUID

from app.schemas.schema_configuration import (
    CreateSchemaConfigurationRequest,
    CreateSchemaConfigurationVersionRequest,
    SchemaConfiguration,
    SchemaConfigurationVersion,
    ValidateSchemaSampleRequest,
    ValidateSchemaSampleResponse,
)


class SchemaConfigurationNotFoundError(
    RuntimeError
):
    """Raised when a configuration is absent or inaccessible."""


class SchemaConfigurationConflictError(
    RuntimeError
):
    """Raised for a safe configuration conflict such as a duplicate name."""


class SchemaConfigurationInactiveError(
    RuntimeError
):
    """Raised when an inactive/deleted version cannot be selected."""


class SchemaConfigurationReader(Protocol):
    """Read accessible schema configurations and immutable versions."""

    def list_accessible_configurations(
        self,
        principal_sub: str,
    ) -> list[SchemaConfiguration]:
        """Return configurations visible to one authenticated subject."""
        ...

    def get_configuration(
        self,
        principal_sub: str,
        configuration_id: UUID,
    ) -> SchemaConfiguration | None:
        """Return one accessible configuration or None."""
        ...

    def get_configuration_version(
        self,
        configuration_version_id: UUID,
    ) -> SchemaConfigurationVersion | None:
        """Resolve the exact immutable version selected by an ingestion."""
        ...


class SchemaConfigurationWriter(Protocol):
    """Create reusable configurations and immutable versions."""

    def create_configuration(
        self,
        principal_sub: str,
        request: CreateSchemaConfigurationRequest,
    ) -> SchemaConfiguration:
        """Create a configuration owned/audited by principal_sub."""
        ...

    def create_version(
        self,
        principal_sub: str,
        configuration_id: UUID,
        request: CreateSchemaConfigurationVersionRequest,
    ) -> SchemaConfigurationVersion:
        """Create a new immutable version under one configuration."""
        ...

    def set_configuration_active(
        self,
        principal_sub: str,
        configuration_id: UUID,
        *,
        is_active: bool,
    ) -> SchemaConfiguration:
        """Activate or deactivate a reusable configuration."""
        ...


class SchemaConfigurationValidator(Protocol):
    """Validate sample records without persisting an ingestion job."""

    def validate_sample(
        self,
        principal_sub: str,
        configuration_id: UUID,
        request: ValidateSchemaSampleRequest,
    ) -> ValidateSchemaSampleResponse:
        """Test sample records against an accessible configuration."""
        ...
