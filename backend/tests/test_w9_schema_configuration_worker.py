from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest

from app.schemas.schema_configuration import (
    SchemaConfigurationVersion,
)
from app.tasks.ingestion_tasks import (
    _detect_source_format,
    _resolve_job_validation_config,
)


def build_schema_version() -> SchemaConfigurationVersion:
    return SchemaConfigurationVersion(
        id=uuid4(),
        configuration_id=uuid4(),
        version=1,
        description="Worker configuration",
        format="TSV",
        delimiter="\t",
        has_header=True,
        encoding="utf-8",
        fields=[
            {
                "source_name": "sample_code",
                "target_name": "sample_id",
                "data_type": "string",
                "required": True,
                "nullable": False,
            }
        ],
        validation_rules=[],
        transformations=[
            {
                "name": "trim_whitespace",
                "parameters": {},
            }
        ],
        is_active=True,
        created_by="w9-worker-test",
        created_at=datetime.now(timezone.utc),
    )


def test_worker_preserves_legacy_validation_config():
    job = SimpleNamespace(
        schema_configuration_version_id=None,
        validation_config={
            "required_columns": ["legacy_id"],
            "rules": {
                "legacy_id": {
                    "required": True,
                    "nullable": False,
                    "type": "string",
                }
            },
            "transformations": {
                "trim_whitespace": True,
                "blank_to_null": False,
                "rename_columns": {},
                "cast_types": True,
            },
            "config_version": "legacy-test",
        },
    )

    config = _resolve_job_validation_config(
        database_session=Mock(),
        job=job,
    )

    assert config.required_columns == ["legacy_id"]
    assert config.config_version == "legacy-test"
    assert config.reject_unexpected_columns is False
    assert config.missing_required_reason_code == "REQUIRED_FIELD"


def test_worker_resolves_selected_immutable_version():
    database_session = Mock()
    version = build_schema_version()
    job = SimpleNamespace(
        schema_configuration_version_id=version.id,
        validation_config={},
    )

    with patch(
        "app.tasks.ingestion_tasks.SqlAlchemySchemaConfigurationRepository"
    ) as repository_class:
        repository = repository_class.return_value
        repository.get_configuration_version_for_job.return_value = version

        config = _resolve_job_validation_config(
            database_session=database_session,
            job=job,
        )

    repository_class.assert_called_once_with(database_session)
    repository.get_configuration_version_for_job.assert_called_once_with(version.id)
    assert config.required_columns == ["sample_id"]
    assert config.transformations.rename_columns == {"sample_code": "sample_id"}
    assert config.config_version == (f"schema-configuration:{version.id}")


def test_worker_rejects_missing_selected_version():
    job = SimpleNamespace(
        schema_configuration_version_id=uuid4(),
        validation_config={},
    )

    with patch(
        "app.tasks.ingestion_tasks.SqlAlchemySchemaConfigurationRepository"
    ) as repository_class:
        repository_class.return_value.get_configuration_version_for_job.return_value = (
            None
        )

        with pytest.raises(
            ValueError,
            match="missing schema configuration version",
        ):
            _resolve_job_validation_config(
                database_session=Mock(),
                job=job,
            )


def test_worker_rejects_invalid_selected_version_id():
    job = SimpleNamespace(
        schema_configuration_version_id="not-a-uuid",
        validation_config={},
    )

    with pytest.raises(
        ValueError,
        match="invalid schema configuration version",
    ):
        _resolve_job_validation_config(
            database_session=Mock(),
            job=job,
        )


def test_worker_detects_tsv_source_format():
    assert _detect_source_format("clinical-samples.tsv") == "tsv"
