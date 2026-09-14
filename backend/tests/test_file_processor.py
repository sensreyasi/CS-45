from pathlib import Path

import pytest

from app.services.file_processor import (
    UnsupportedFileFormatError,
    batch_records,
    iterate_records,
    process_file,
)


SAMPLE_DATA_DIRECTORY = (
    Path(__file__).parent / "sample_data"
)

TEST_JOB_ID = "job-pallavi-test-001"


def test_json_reader_is_selected():
    records = list(
        iterate_records(
            SAMPLE_DATA_DIRECTORY / "valid_sample.json",
            source_format="json",
        )
    )

    assert len(records) == 3
    assert records[0]["payload"]["variant_id"] == "rs1001"


def test_json_extension_form_is_supported():
    records = list(
        iterate_records(
            SAMPLE_DATA_DIRECTORY / "valid_sample.json",
            source_format=".json",
        )
    )

    assert len(records) == 3


def test_ndjson_reader_is_selected():
    records = list(
        iterate_records(
            SAMPLE_DATA_DIRECTORY / "valid_sample.ndjson",
            source_format="ndjson",
        )
    )

    assert len(records) == 3
    assert records[0]["source_line"] == 1


def test_normal_json_is_not_treated_as_ndjson():
    records = list(
        iterate_records(
            SAMPLE_DATA_DIRECTORY / "valid_sample.json",
            source_format="ndjson",
        )
    )

    assert len(records) != 3 or any(
        record["parse_errors"]
        for record in records
    )


def test_unsupported_format_is_rejected():
    with pytest.raises(
        UnsupportedFileFormatError,
        match="Unsupported source format",
    ):
        list(
            iterate_records(
                "sample.txt",
                source_format="txt",
            )
        )


def test_records_are_split_into_batches():
    records = [
        {"record_index": 1},
        {"record_index": 2},
        {"record_index": 3},
        {"record_index": 4},
        {"record_index": 5},
    ]

    batches = list(
        batch_records(
            records,
            batch_size=2,
        )
    )

    assert len(batches) == 3
    assert len(batches[0]) == 2
    assert len(batches[1]) == 2
    assert len(batches[2]) == 1


def test_batch_size_one():
    records = [
        {"record_index": 1},
        {"record_index": 2},
    ]

    batches = list(
        batch_records(
            records,
            batch_size=1,
        )
    )

    assert len(batches) == 2
    assert len(batches[0]) == 1
    assert len(batches[1]) == 1


def test_invalid_batch_size_is_rejected():
    with pytest.raises(
        ValueError,
        match="batch_size must be greater than zero",
    ):
        list(
            batch_records(
                [],
                batch_size=0,
            )
        )


def test_csv_reader_is_selected():
    records = list(
        iterate_records(
            SAMPLE_DATA_DIRECTORY / "valid_sample.csv",
            source_format="csv",
        )
    )

    assert len(records) == 3
    assert records[0]["record_index"] == 1
    assert records[0]["source_line"] == 2
    assert records[0]["payload"]["variant_id"] == "rs1001"


def test_csv_extension_form_is_supported():
    records = list(
        iterate_records(
            SAMPLE_DATA_DIRECTORY / "valid_sample.csv",
            source_format=".csv",
        )
    )

    assert len(records) == 3


def test_process_file_accepts_valid_json():
    result = process_file(
        SAMPLE_DATA_DIRECTORY / "valid_sample.json",
        source_format="json",
        job_id=TEST_JOB_ID,
        validator=lambda payload, config: [],
        batch_size=2,
    )

    assert result["processed_count"] == 3
    assert result["accepted_count"] == 3
    assert result["rejected_count"] == 0
    assert result["error_count"] == 0
    assert result["completed_batches"] == 2


def test_multiple_errors_count_as_one_rejected_record():
    def validator(payload, config):
        if payload["variant_id"] == "rs1002":
            return [
                "position is invalid",
                "p_value is invalid",
            ]
        return []

    result = process_file(
        SAMPLE_DATA_DIRECTORY / "valid_sample.json",
        source_format="json",
        job_id=TEST_JOB_ID,
        validator=validator,
        batch_size=2,
    )

    assert result["processed_count"] == 3
    assert result["accepted_count"] == 2
    assert result["rejected_count"] == 1
    assert result["error_count"] == 2


def test_ndjson_parse_error_counts_as_rejection():
    result = process_file(
        SAMPLE_DATA_DIRECTORY / "malformed_line_sample.ndjson",
        source_format="ndjson",
        job_id=TEST_JOB_ID,
        validator=lambda payload, config: [],
        batch_size=2,
    )

    assert result["processed_count"] == 3
    assert result["accepted_count"] == 2
    assert result["rejected_count"] == 1
    assert result["error_count"] == 1


def test_process_file_calls_batch_writer():
    written_batches = []

    def fake_writer(
        job_id,
        batch_number,
        accepted,
        rejected,
    ):
        written_batches.append(
            {
                "job_id": job_id,
                "batch_number": batch_number,
                "accepted": accepted,
                "rejected": rejected,
            }
        )

    process_file(
        SAMPLE_DATA_DIRECTORY / "valid_sample.json",
        source_format="json",
        job_id=TEST_JOB_ID,
        validator=lambda payload, config: [],
        batch_writer=fake_writer,
        batch_size=2,
    )

    assert len(written_batches) == 2
    assert written_batches[0]["job_id"] == TEST_JOB_ID
    assert written_batches[0]["batch_number"] == 1
    assert len(written_batches[0]["accepted"]) == 2
    assert len(written_batches[1]["accepted"]) == 1


def test_checkpoint_runs_after_each_batch():
    checkpoints = []

    def fake_checkpoint(
        job_id,
        batch_number,
        processed_count,
    ):
        checkpoints.append(
            (
                job_id,
                batch_number,
                processed_count,
            )
        )

    process_file(
        SAMPLE_DATA_DIRECTORY / "valid_sample.json",
        source_format="json",
        job_id=TEST_JOB_ID,
        validator=lambda payload, config: [],
        checkpoint_callback=fake_checkpoint,
        batch_size=2,
    )

    assert checkpoints == [
        (TEST_JOB_ID, 1, 2),
        (TEST_JOB_ID, 2, 3),
    ]


def test_json_native_values_reach_validator():
    seen_payloads = []

    def validator(payload, config):
        seen_payloads.append(payload)
        errors = []

        position = payload.get("position")
        p_value = payload.get("p_value")

        if not isinstance(position, int):
            errors.append(
                {
                    "field_path": "position",
                    "reason_code": "TYPE_MISMATCH",
                    "message": "position must be an integer",
                }
            )

        if not isinstance(p_value, (int, float)):
            errors.append(
                {
                    "field_path": "p_value",
                    "reason_code": "TYPE_MISMATCH",
                    "message": "p_value must be numeric",
                }
            )

        return errors

    result = process_file(
        SAMPLE_DATA_DIRECTORY / "valid_sample.json",
        source_format="json",
        job_id=TEST_JOB_ID,
        validator=validator,
        batch_size=2,
    )

    assert result["processed_count"] == 3
    assert result["accepted_count"] == 3
    assert result["rejected_count"] == 0
    assert isinstance(seen_payloads[0]["position"], int)
    assert isinstance(seen_payloads[0]["p_value"], float)


def test_structured_validation_errors_are_preserved():
    written_batches = []

    def validator(payload, config):
        if payload["variant_id"] == "rs1002":
            return [
                {
                    "field_path": "position",
                    "reason_code": "TYPE_MISMATCH",
                    "message": "position must be an integer",
                },
                {
                    "field_path": "p_value",
                    "reason_code": "INVALID_VALUE",
                    "message": "p_value is invalid",
                },
            ]
        return []

    def fake_writer(
        job_id,
        batch_number,
        accepted,
        rejected,
    ):
        written_batches.append(
            {
                "job_id": job_id,
                "batch_number": batch_number,
                "accepted": accepted,
                "rejected": rejected,
            }
        )

    result = process_file(
        SAMPLE_DATA_DIRECTORY / "valid_sample.json",
        source_format="json",
        job_id=TEST_JOB_ID,
        validator=validator,
        batch_writer=fake_writer,
        batch_size=3,
    )

    assert result["rejected_count"] == 1
    assert result["error_count"] == 2

    rejected = written_batches[0]["rejected"][0]

    assert len(rejected["errors"]) == 2
    assert rejected["errors"][0]["reason_code"] == "TYPE_MISMATCH"
    assert rejected["errors"][1]["reason_code"] == "INVALID_VALUE"


def test_validation_config_is_passed_to_validator():
    seen_configs = []

    validation_config = {
        "position": {
            "type": "integer",
            "minimum": 1,
        },
        "p_value": {
            "type": "number",
            "minimum": 0,
            "maximum": 1,
        },
    }

    def validator(payload, config):
        seen_configs.append(config)
        return []

    result = process_file(
        SAMPLE_DATA_DIRECTORY / "valid_sample.json",
        source_format="json",
        job_id=TEST_JOB_ID,
        validation_config=validation_config,
        validator=validator,
        batch_size=2,
    )

    assert result["processed_count"] == 3
    assert result["accepted_count"] == 3
    assert len(seen_configs) == 3
    assert seen_configs[0] == validation_config
    assert seen_configs[1] == validation_config
    assert seen_configs[2] == validation_config


def test_validator_can_use_validation_config():
    validation_config = {
        "minimum_position": 20000,
    }

    def validator(payload, config):
        errors = []

        if payload["position"] < config["minimum_position"]:
            errors.append(
                {
                    "field_path": "position",
                    "reason_code": "MINIMUM_VALUE",
                    "message": (
                        "position is below the configured minimum"
                    ),
                }
            )

        return errors

    result = process_file(
        SAMPLE_DATA_DIRECTORY / "valid_sample.json",
        source_format="json",
        job_id=TEST_JOB_ID,
        validation_config=validation_config,
        validator=validator,
        batch_size=2,
    )

    assert result["processed_count"] == 3
    assert result["accepted_count"] == 2
    assert result["rejected_count"] == 1
    assert result["error_count"] == 1


def test_empty_job_id_is_rejected():
    with pytest.raises(
        ValueError,
        match="job_id must not be empty",
    ):
        process_file(
            SAMPLE_DATA_DIRECTORY / "valid_sample.json",
            source_format="json",
            job_id="",
            validator=lambda payload, config: [],
        )


def test_batch_writer_receives_job_id():
    received_job_ids = []

    def fake_writer(
        job_id,
        batch_number,
        accepted,
        rejected,
    ):
        received_job_ids.append(job_id)

    process_file(
        SAMPLE_DATA_DIRECTORY / "valid_sample.json",
        source_format="json",
        job_id=TEST_JOB_ID,
        validator=lambda payload, config: [],
        batch_writer=fake_writer,
        batch_size=2,
    )

    assert received_job_ids == [
        TEST_JOB_ID,
        TEST_JOB_ID,
    ]

def test_resume_skips_completed_batches():
    written_batches = []

    def fake_writer(
        job_id,
        batch_number,
        accepted,
        rejected,
    ):
        written_batches.append(
            batch_number
        )

    result = process_file(
        SAMPLE_DATA_DIRECTORY
        / "valid_sample.json",
        source_format="json",
        job_id=TEST_JOB_ID,
        validator=lambda payload, config: [],
        batch_writer=fake_writer,
        batch_size=2,
        start_batch=2,
    )

    assert written_batches == [2]

    assert result["processed_count"] == 1
    assert result["accepted_count"] == 1
    assert result["rejected_count"] == 0
    assert result["completed_batches"] == 2

def test_resume_only_checkpoints_new_batches():
    checkpoints = []

    def fake_checkpoint(
        job_id,
        batch_number,
        processed_count,
    ):
        checkpoints.append(
            (
                job_id,
                batch_number,
                processed_count,
            )
        )

    process_file(
        SAMPLE_DATA_DIRECTORY
        / "valid_sample.json",
        source_format="json",
        job_id=TEST_JOB_ID,
        validator=lambda payload, config: [],
        checkpoint_callback=fake_checkpoint,
        batch_size=2,
        start_batch=2,
    )

    assert checkpoints == [
        (TEST_JOB_ID, 2, 1),
    ]

def test_resume_does_not_rewrite_old_batches():
    written_batches = []

    def fake_writer(
        job_id,
        batch_number,
        accepted,
        rejected,
    ):
        written_batches.append(
            {
                "job_id": job_id,
                "batch_number": batch_number,
            }
        )

    process_file(
        SAMPLE_DATA_DIRECTORY
        / "valid_sample.json",
        source_format="json",
        job_id=TEST_JOB_ID,
        validator=lambda payload, config: [],
        batch_writer=fake_writer,
        batch_size=2,
        start_batch=2,
    )

    assert written_batches == [
        {
            "job_id": TEST_JOB_ID,
            "batch_number": 2,
        }
    ]

def test_invalid_start_batch_is_rejected():
    with pytest.raises(
        ValueError,
        match=(
            "start_batch must be greater than "
            "or equal to 1"
        ),
    ):
        process_file(
            SAMPLE_DATA_DIRECTORY
            / "valid_sample.json",
            source_format="json",
            job_id=TEST_JOB_ID,
            validator=lambda payload, config: [],
            start_batch=0,
        )