"""Production wiring tests for the Week 9 schema API."""

from unittest.mock import Mock

from app.api.schema_configurations_contract import (
    get_schema_configuration_repository,
    get_schema_configuration_validator,
)
from app.main import app
from app.services.schema_configuration_repository import (
    SqlAlchemySchemaConfigurationRepository,
)
from app.services.schema_configuration_validator import (
    SchemaConfigurationSampleValidator,
)


def test_production_app_exposes_schema_configuration_routes():
    expected_paths = {
        "/api/v1/schema-configurations",
        ("/api/v1/schema-configurations/{configuration_id}"),
        ("/api/v1/schema-configurations/{configuration_id}/versions"),
        ("/api/v1/schema-configurations/{configuration_id}/validate-sample"),
        ("/api/v1/schema-configurations/{configuration_id}/activate"),
        ("/api/v1/schema-configurations/{configuration_id}/deactivate"),
    }

    available_paths = set(app.openapi()["paths"])

    assert expected_paths <= available_paths


def test_production_repository_uses_request_database_session():
    database_session = Mock()

    repository = get_schema_configuration_repository(database_session)

    assert isinstance(
        repository,
        SqlAlchemySchemaConfigurationRepository,
    )
    assert repository.database_session is database_session


def test_production_validator_uses_schema_repository():
    repository = Mock()

    validator = get_schema_configuration_validator(repository)

    assert isinstance(
        validator,
        SchemaConfigurationSampleValidator,
    )
    assert validator.repository is repository
