from uuid import uuid4

import pytest
from sqlalchemy import delete

from app.database.connection import SessionLocal
from app.models.database_models import (
    SchemaConfiguration as SchemaConfigurationRecord,
)
from app.models.database_models import (
    SchemaConfigurationVersion as SchemaConfigurationVersionRecord,
)
from app.schemas.schema_configuration import (
    CreateSchemaConfigurationRequest,
    CreateSchemaConfigurationVersionRequest,
)
from app.services.schema_configuration_contract import (
    SchemaConfigurationConflictError,
    SchemaConfigurationInactiveError,
)
from app.services.schema_configuration_repository import (
    SqlAlchemySchemaConfigurationRepository,
)


def _configuration_request(
    name: str,
) -> CreateSchemaConfigurationRequest:
    return CreateSchemaConfigurationRequest(
        name=name,
        description="Clinical sample schema",
        format="TSV",
        delimiter="\t",
        has_header=True,
        encoding="utf-8",
        fields=[
            {
                "source_name": "sample_id",
                "target_name": "sample_id",
                "data_type": "string",
                "required": True,
                "nullable": False,
            },
            {
                "source_name": "score",
                "target_name": "score",
                "data_type": "float",
                "required": False,
                "nullable": True,
            },
        ],
        validation_rules=[
            {
                "name": "not_empty",
                "parameters": {
                    "field": "sample_id",
                },
            }
        ],
        transformations=[
            {
                "name": "trim",
                "parameters": {
                    "field": "sample_id",
                },
            }
        ],
    )


def _remove_configuration(
    database_session,
    configuration_id,
) -> None:
    database_session.rollback()
    database_session.execute(
        delete(SchemaConfigurationRecord).where(
            SchemaConfigurationRecord.id == str(configuration_id)
        )
    )
    database_session.commit()


def test_create_and_read_configuration_snapshot():
    database_session = SessionLocal()
    configuration_id = None

    try:
        repository = SqlAlchemySchemaConfigurationRepository(database_session)

        configuration = repository.create_configuration(
            principal_sub="week9-admin",
            request=_configuration_request(f"clinical-tsv-{uuid4()}"),
        )
        configuration_id = configuration.id

        assert configuration.active_version_id is not None
        assert configuration.created_by == "week9-admin"
        assert configuration.is_active is True

        version = repository.get_configuration_version(configuration.active_version_id)

        assert version is not None
        assert version.version == 1
        assert version.format == "TSV"
        assert version.delimiter == "\t"
        assert len(version.fields) == 2
        assert version.fields[0].source_name == "sample_id"
        assert version.fields[0].required is True
        assert version.fields[0].nullable is False
        assert version.validation_rules[0].name == "not_empty"
        assert version.transformations[0].name == "trim"

        viewer_result = repository.get_configuration(
            principal_sub="week9-viewer",
            configuration_id=configuration.id,
        )

        assert viewer_result is not None
        assert viewer_result.id == configuration.id

        viewer_catalogue = repository.list_accessible_configurations("week9-viewer")

        assert configuration.id in {item.id for item in viewer_catalogue}

    finally:
        if configuration_id is not None:
            _remove_configuration(
                database_session,
                configuration_id,
            )

        database_session.close()


def test_new_version_preserves_previous_snapshot():
    database_session = SessionLocal()
    configuration_id = None

    try:
        repository = SqlAlchemySchemaConfigurationRepository(database_session)

        configuration = repository.create_configuration(
            principal_sub="version-admin",
            request=_configuration_request(f"version-history-{uuid4()}"),
        )
        configuration_id = configuration.id
        original_version_id = configuration.active_version_id

        second_version = repository.create_version(
            principal_sub="version-admin",
            configuration_id=configuration.id,
            request=(
                CreateSchemaConfigurationVersionRequest(
                    description="CSV version",
                    format="CSV",
                    delimiter=",",
                    has_header=True,
                    encoding="utf-8",
                    fields=[
                        {
                            "source_name": "sample_id",
                            "target_name": "sample_id",
                            "data_type": "string",
                            "required": True,
                            "nullable": False,
                        }
                    ],
                    validation_rules=[],
                    transformations=[],
                )
            ),
        )

        assert second_version.version == 2
        assert second_version.format == "CSV"
        assert second_version.id != original_version_id

        original_version = repository.get_configuration_version(original_version_id)

        assert original_version is not None
        assert original_version.version == 1
        assert original_version.format == "TSV"
        assert len(original_version.fields) == 2

        updated_configuration = repository.get_configuration(
            principal_sub="version-viewer",
            configuration_id=configuration.id,
        )

        assert updated_configuration is not None
        assert updated_configuration.active_version_id == second_version.id

    finally:
        if configuration_id is not None:
            _remove_configuration(
                database_session,
                configuration_id,
            )

        database_session.close()


def test_duplicate_name_and_inactive_version_handling():
    database_session = SessionLocal()
    configuration_id = None

    try:
        repository = SqlAlchemySchemaConfigurationRepository(database_session)
        request = _configuration_request(f"duplicate-{uuid4()}")

        configuration = repository.create_configuration(
            principal_sub="duplicate-admin",
            request=request,
        )
        configuration_id = configuration.id

        with pytest.raises(SchemaConfigurationConflictError):
            repository.create_configuration(
                principal_sub="duplicate-admin",
                request=request,
            )

        version_record = database_session.get(
            SchemaConfigurationVersionRecord,
            str(configuration.active_version_id),
        )

        assert version_record is not None

        version_record.is_active = False
        database_session.commit()

        with pytest.raises(SchemaConfigurationInactiveError):
            repository.get_configuration_version(configuration.active_version_id)

    finally:
        if configuration_id is not None:
            _remove_configuration(
                database_session,
                configuration_id,
            )

        database_session.close()


def test_configuration_can_be_deactivated_and_reactivated():
    database_session = SessionLocal()
    configuration_id = None

    try:
        repository = (
            SqlAlchemySchemaConfigurationRepository(
                database_session
            )
        )

        configuration = repository.create_configuration(
            principal_sub="lifecycle-admin",
            request=_configuration_request(
                f"lifecycle-{uuid4()}"
            ),
        )
        configuration_id = configuration.id

        deactivated = (
            repository.set_configuration_active(
                principal_sub="lifecycle-admin",
                configuration_id=configuration.id,
                is_active=False,
            )
        )

        assert deactivated.is_active is False

        with pytest.raises(
            SchemaConfigurationInactiveError
        ):
            repository.get_configuration_version(
                configuration.active_version_id
            )

        retry_version = (
            repository.get_configuration_version_for_job(
                configuration.active_version_id
            )
        )

        assert retry_version is not None
        assert retry_version.id == (
            configuration.active_version_id
        )

        assert repository.get_configuration(
            principal_sub="lifecycle-viewer",
            configuration_id=configuration.id,
        ) is None

        reactivated = (
            repository.set_configuration_active(
                principal_sub="lifecycle-admin",
                configuration_id=configuration.id,
                is_active=True,
            )
        )

        assert reactivated.is_active is True

        visible = repository.get_configuration(
            principal_sub="lifecycle-viewer",
            configuration_id=configuration.id,
        )

        assert visible is not None
        assert visible.id == configuration.id

    finally:
        if configuration_id is not None:
            _remove_configuration(
                database_session,
                configuration_id,
            )

        database_session.close()
