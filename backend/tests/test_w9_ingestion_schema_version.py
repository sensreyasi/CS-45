from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError

from app.database.connection import SessionLocal
from app.models.database_models import Dataset
from app.models.database_models import (
    SchemaConfiguration as SchemaConfigurationRecord,
)
from app.models.database_models import (
    SchemaConfigurationVersion as SchemaConfigurationVersionRecord,
)
from app.schemas.schema_configuration import (
    CreateSchemaConfigurationRequest,
)
from app.services.database_service import (
    create_dataset,
    create_file_asset,
    create_ingestion_job,
    get_ingestion_job,
)
from app.services.schema_configuration_contract import (
    SchemaConfigurationInactiveError,
    SchemaConfigurationNotFoundError,
)
from app.services.schema_configuration_repository import (
    SqlAlchemySchemaConfigurationRepository,
)


def _schema_request(
    name: str,
) -> CreateSchemaConfigurationRequest:
    return CreateSchemaConfigurationRequest(
        name=name,
        description="TSV ingestion schema",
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
            }
        ],
        validation_rules=[],
        transformations=[],
    )


def _cleanup(
    database_session,
    dataset_id: int | None,
    configuration_id,
) -> None:
    database_session.rollback()

    if dataset_id is not None:
        database_session.execute(delete(Dataset).where(Dataset.id == dataset_id))

    if configuration_id is not None:
        database_session.execute(
            delete(SchemaConfigurationRecord).where(
                SchemaConfigurationRecord.id == str(configuration_id)
            )
        )

    database_session.commit()


def test_ingestion_job_persists_exact_schema_version():
    database_session = SessionLocal()
    dataset_id = None
    configuration_id = None

    try:
        repository = SqlAlchemySchemaConfigurationRepository(database_session)

        configuration = repository.create_configuration(
            principal_sub="ingestion-admin",
            request=_schema_request(f"ingestion-schema-{uuid4()}"),
        )
        configuration_id = configuration.id
        selected_version_id = configuration.active_version_id

        assert selected_version_id is not None

        dataset = create_dataset(
            database_session=database_session,
            name=f"Schema Version Dataset {uuid4()}",
            owner_sub="ingestion-admin",
        )
        dataset_id = dataset.id

        content = b"sample_id\tvalue\nS1\t1\n"

        file_asset = create_file_asset(
            database_session=database_session,
            dataset_id=dataset.id,
            original_filename="samples.tsv",
            stored_filename=(f"tests/{uuid4()}-samples.tsv"),
            file_size=len(content),
            checksum_sha256=sha256(content).hexdigest(),
        )

        legacy_job = create_ingestion_job(
            database_session=database_session,
            job_id=str(uuid4()),
            file_id=file_asset.id,
        )

        assert legacy_job.schema_configuration_version_id is None

        selected_job_id = str(uuid4())

        selected_job = create_ingestion_job(
            database_session=database_session,
            job_id=selected_job_id,
            file_id=file_asset.id,
            schema_configuration_version_id=(selected_version_id),
        )

        assert selected_job.schema_configuration_version_id == str(selected_version_id)

        retrieved_job = get_ingestion_job(
            database_session=database_session,
            job_id=selected_job_id,
        )

        assert retrieved_job is not None
        assert retrieved_job.schema_configuration_version_id == str(selected_version_id)
        with pytest.raises(IntegrityError):
            database_session.execute(
                delete(SchemaConfigurationVersionRecord).where(
                    SchemaConfigurationVersionRecord.id == str(selected_version_id)
                )
            )
            database_session.commit()

        database_session.rollback()

        database_session.rollback()

        version_record = database_session.get(
            SchemaConfigurationVersionRecord,
            str(selected_version_id),
        )

        assert version_record is not None

        version_record.is_active = False
        database_session.commit()

        with pytest.raises(SchemaConfigurationInactiveError):
            create_ingestion_job(
                database_session=database_session,
                job_id=str(uuid4()),
                file_id=file_asset.id,
                schema_configuration_version_id=(selected_version_id),
            )

        with pytest.raises(SchemaConfigurationNotFoundError):
            create_ingestion_job(
                database_session=database_session,
                job_id=str(uuid4()),
                file_id=file_asset.id,
                schema_configuration_version_id=(uuid4()),
            )

    finally:
        _cleanup(
            database_session,
            dataset_id,
            configuration_id,
        )
        database_session.close()
