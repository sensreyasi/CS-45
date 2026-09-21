import json
from pathlib import Path

import pytest

from app.schemas.validation_config import (
    FieldValidationRule,
    TransformationConfig,
    ValidationConfig,
    default_scientific_validation_config,
)
from app.services.file_processor import process_file
from app.services.json_reader import JSONParseError
from app.services.record_validator import build_validator

FIXTURE_DIR = (
    Path(__file__).parent
    / "fixtures"
    / "validation"
)

MANIFEST_PATH = (
    FIXTURE_DIR
    / "expected_results.json"
)

TEST_JOB_ID = "00000000-0000-0000-0000-000000000001"


def load_manifest():
    return json.loads(
        MANIFEST_PATH.read_text(
            encoding="utf-8"
        )
    )


def make_nested_gene_score_config():
    return ValidationConfig(
        rules={
            "gene.score": FieldValidationRule(
                required=True,
                type="float",
                minimum=0,
            ),
        },
        transformations=TransformationConfig(
            trim_whitespace=True,
            blank_to_null=True,
            cast_types=True,
        ),
        config_version="validation-v1",
    )


def get_config(config_name):
    if config_name == "default_scientific":
        return (
            default_scientific_validation_config()
        )

    if config_name == "nested_gene_score":
        return make_nested_gene_score_config()

    raise AssertionError(
        f"Unknown validation config: {config_name}"
    )


def collect_reason_codes(rejected_batches):
    reason_codes = []

    for rejected_record in rejected_batches:
        for error in rejected_record["errors"]:
            if isinstance(error, dict):
                reason_codes.append(
                    error.get("reason_code")
                )

    return reason_codes


@pytest.mark.parametrize(
    "fixture_name",
    [
        "valid.json",
        "mixed.json",
        "all_invalid.json",
        "multiple_errors.json",
        "missing_null_type.json",
        "nested.json",
        "valid.ndjson",
        "mixed.ndjson",
        "malformed_line.ndjson",
    ],
)
def test_validation_fixture_matches_manifest(
    fixture_name,
):
    manifest = load_manifest()
    expected = manifest[fixture_name]

    config = get_config(
        expected["validation_config"]
    )

    validator = build_validator(
        config
    )

    rejected_records = []

    def batch_writer(
        job_id,
        batch_number,
        accepted,
        rejected,
        rejected_records=rejected_records,
    ):
        del job_id
        del batch_number
        del accepted

        rejected_records.extend(
            rejected
        )

    result = process_file(
        file_location=(
            FIXTURE_DIR
            / fixture_name
        ),
        source_format=(
            expected["source_format"]
        ),
        job_id=TEST_JOB_ID,
        validator=validator,
        batch_writer=batch_writer,
        batch_size=2,
    )

    assert (
        result["accepted_count"]
        == expected["accepted"]
    )

    assert (
        result["rejected_count"]
        == expected["rejected"]
    )

    assert (
        result["error_count"]
        == expected["error_count"]
    )

    actual_reason_codes = (
        collect_reason_codes(
            rejected_records
        )
    )

    assert sorted(actual_reason_codes) == sorted(
        expected["reason_codes"]
    )


def test_malformed_json_matches_manifest():
    manifest = load_manifest()

    expected = manifest[
        "malformed.json"
    ]

    assert (
        expected["expected_exception"]
        == "JSONParseError"
    )

    with pytest.raises(
        JSONParseError,
        match="Malformed JSON document",
    ):
        process_file(
            file_location=(
                FIXTURE_DIR
                / "malformed.json"
            ),
            source_format="json",
            job_id=TEST_JOB_ID,
            validator=build_validator(
                default_scientific_validation_config()
            ),
            batch_size=2,
        )


def test_malformed_ndjson_retains_source_line():
    rejected_records = []

    def batch_writer(
        job_id,
        batch_number,
        accepted,
        rejected,
        rejected_records=rejected_records,
    ):
        del job_id
        del batch_number
        del accepted

        rejected_records.extend(
            rejected
        )

    process_file(
        file_location=(
            FIXTURE_DIR
            / "malformed_line.ndjson"
        ),
        source_format="ndjson",
        job_id=TEST_JOB_ID,
        validator=build_validator(
            default_scientific_validation_config()
        ),
        batch_writer=batch_writer,
        batch_size=2,
    )

    parse_error_record = next(
        item
        for item in rejected_records
        if any(
            error.get("reason_code")
            == "PARSE_ERROR"
            for error in item["errors"]
            if isinstance(error, dict)
        )
    )

    assert (
        parse_error_record["source_line"]
        == 2
    )


def test_multiple_errors_are_one_rejected_record():
    result = process_file(
        file_location=(
            FIXTURE_DIR
            / "multiple_errors.json"
        ),
        source_format="json",
        job_id=TEST_JOB_ID,
        validator=build_validator(
            default_scientific_validation_config()
        ),
        batch_size=2,
    )

    assert result["processed_count"] == 1
    assert result["accepted_count"] == 0
    assert result["rejected_count"] == 1
    assert result["error_count"] == 3


def test_equivalent_data_has_same_outcome_across_formats():
    fixtures = [
        ("equivalent.csv", "csv"),
        ("equivalent.json", "json"),
        ("equivalent.ndjson", "ndjson"),
    ]

    outcomes = {}

    for fixture_name, source_format in fixtures:
        rejected_records = []

        def batch_writer(
            job_id,
            batch_number,
            accepted,
            rejected,
            rejected_records=rejected_records,
        ):
            del job_id
            del batch_number
            del accepted

            rejected_records.extend(
                rejected
            )

        result = process_file(
            file_location=(
                FIXTURE_DIR
                / fixture_name
            ),
            source_format=source_format,
            job_id=TEST_JOB_ID,
            validator=build_validator(
                default_scientific_validation_config()
            ),
            batch_writer=batch_writer,
            batch_size=2,
        )

        outcomes[source_format] = {
            "processed": result[
                "processed_count"
            ],
            "accepted": result[
                "accepted_count"
            ],
            "rejected": result[
                "rejected_count"
            ],
            "error_count": result[
                "error_count"
            ],
            "reason_codes": sorted(
                collect_reason_codes(
                    rejected_records
                )
            ),
        }

    assert (
        outcomes["csv"]
        == outcomes["json"]
        == outcomes["ndjson"]
    )

    assert outcomes["csv"] == {
        "processed": 2,
        "accepted": 1,
        "rejected": 1,
        "error_count": 3,
        "reason_codes": [
            "MAXIMUM_VALUE",
            "MINIMUM_VALUE",
            "NULL_NOT_ALLOWED",
        ],
    }