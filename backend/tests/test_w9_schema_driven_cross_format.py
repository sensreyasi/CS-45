from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.schemas.schema_configuration import (
    SchemaConfigurationVersion,
)
from app.services.file_processor import process_file
from app.services.record_validator import build_validator
from app.services.schema_configuration_validator import (
    schema_configuration_to_validation_config,
)


def build_schema_version() -> SchemaConfigurationVersion:
    return SchemaConfigurationVersion(
        id=uuid4(),
        configuration_id=uuid4(),
        version=1,
        description="Cross-format schema",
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
            },
            {
                "source_name": "source_age",
                "target_name": "patient_age",
                "data_type": "integer",
                "required": True,
                "nullable": False,
            },
        ],
        validation_rules=[
            {
                "name": "minimum",
                "parameters": {
                    "field": "source_age",
                    "value": 18,
                },
            }
        ],
        transformations=[
            {
                "name": "trim_whitespace",
                "parameters": {},
            },
            {
                "name": "blank_to_null",
                "parameters": {},
            },
        ],
        is_active=True,
        created_by="w9-cross-format-test",
        created_at=datetime.now(timezone.utc),
    )


@pytest.mark.parametrize(
    ("source_format", "suffix", "contents"),
    [
        (
            "csv",
            ".csv",
            ("sample_code,source_age\n sample-001 ,21\nsample-002,invalid-age\n"),
        ),
        (
            "tsv",
            ".tsv",
            ("sample_code\tsource_age\n sample-001 \t21\nsample-002\tinvalid-age\n"),
        ),
        (
            "json",
            ".json",
            (
                "["
                '{"sample_code":" sample-001 ",'
                '"source_age":"21"},'
                '{"sample_code":"sample-002",'
                '"source_age":"invalid-age"}'
                "]"
            ),
        ),
        (
            "ndjson",
            ".ndjson",
            (
                '{"sample_code":" sample-001 ",'
                '"source_age":"21"}\n'
                '{"sample_code":"sample-002",'
                '"source_age":"invalid-age"}\n'
            ),
        ),
    ],
)
def test_same_schema_mapping_and_validation_across_formats(
    tmp_path,
    source_format,
    suffix,
    contents,
):
    source_path = tmp_path / f"records{suffix}"
    source_path.write_text(
        contents,
        encoding="utf-8",
    )

    version = build_schema_version()
    config = schema_configuration_to_validation_config(version)
    validator = build_validator(config)

    accepted_records = []
    rejected_records = []

    def capture_batch(
        job_id,
        batch_number,
        accepted_batch,
        rejected_batch,
    ):
        assert job_id == "w9-cross-format-job"
        assert batch_number == 1
        accepted_records.extend(accepted_batch)
        rejected_records.extend(rejected_batch)

    result = process_file(
        file_location=source_path,
        source_format=source_format,
        job_id="w9-cross-format-job",
        validation_config=config.model_dump(mode="json"),
        validator=validator,
        batch_writer=capture_batch,
        batch_size=100,
    )

    assert result["processed_count"] == 2
    assert result["accepted_count"] == 1
    assert result["rejected_count"] == 1

    assert accepted_records[0]["record_data"] == {
        "sample_id": "sample-001",
        "patient_age": 21,
    }

    assert rejected_records[0]["record_data"] == {
        "sample_code": "sample-002",
        "source_age": "invalid-age",
    }
    assert rejected_records[0]["errors"][0]["reason_code"] == "INVALID_TYPE"
    assert rejected_records[0]["errors"][0]["field_path"] == "patient_age"
