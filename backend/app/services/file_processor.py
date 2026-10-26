from collections.abc import Callable, Iterable, Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

from app.services.csv_parser import (
    iterate_csv_records,
)
from app.services.json_reader import (
    iterate_json_records,
)
from app.services.ndjson_reader import (
    iterate_ndjson_records,
)
from app.services.tsv_reader import (
    iterate_tsv_records,
)

Validator = Callable[
    [
        dict[str, Any],
        dict[str, Any] | None,
    ],
    dict[str, Any] | list[Any] | str | None,
]

BatchWriter = Callable[
    [
        str,
        int,
        list[dict[str, Any]],
        list[dict[str, Any]],
    ],
    None,
]

CheckpointCallback = Callable[
    [str, int, int],
    None,
]


class UnsupportedFileFormatError(ValueError):
    """Raised when the requested source format is not supported."""


def iterate_records(
    file_location: str | Path,
    source_format: str,
    validation_config: dict[str, Any] | None = None,
) -> Iterator[dict[str, Any]]:
    """
    Select the correct reader for the source format.

    CSV, JSON and NDJSON are supported through
    one common record-processing interface.
    """

    normalised_format = (
        source_format
        .strip()
        .lower()
        .lstrip(".")
    )

    if normalised_format == "csv":
        required_columns = None

        if validation_config is not None:
            configured_source_columns = (
                validation_config.get(
                    "source_required_columns"
                )
            )
            configured_target_columns = (
                validation_config.get(
                    "required_columns"
                )
            )

            if isinstance(
                configured_source_columns,
                list,
            ) and configured_source_columns:
                required_columns = [
                    str(column)
                    for column in (
                        configured_source_columns
                    )
                ]
            elif isinstance(
                configured_target_columns,
                list,
            ):
                required_columns = [
                    str(column)
                    for column in (
                        configured_target_columns
                    )
                ]

        yield from iterate_csv_records(
            file_location,
            required_columns=required_columns,
        )
        return

    if normalised_format == "json":
        yield from iterate_json_records(
            file_location
        )
        return

    if normalised_format == "ndjson":
        yield from iterate_ndjson_records(
            file_location
        )
        return

    if normalised_format == "tsv":
        yield from iterate_tsv_records(
            file_location
        )
        return

    raise UnsupportedFileFormatError(
        f"Unsupported source format: {source_format}"
    )


def batch_records(
    records: Iterable[dict[str, Any]],
    batch_size: int = 1000,
) -> Iterator[list[dict[str, Any]]]:
    """
    Group records into bounded-size batches.

    This prevents downstream processing from needing
    one huge in-memory record list.
    """

    if batch_size <= 0:
        raise ValueError(
            "batch_size must be greater than zero"
        )

    batch: list[dict[str, Any]] = []

    for record in records:
        batch.append(record)

        if len(batch) >= batch_size:
            yield batch
            batch = []

    if batch:
        yield batch


def _normalise_validation_errors(
    validation_result: list[Any] | str | None,
) -> list[Any]:
    """
    Convert different validator outputs into one error list.

    This lets the processor work with the current validator
    and with structured validation errors.
    """

    if validation_result is None:
        return []

    if isinstance(validation_result, str):
        cleaned = validation_result.strip()

        return [cleaned] if cleaned else []

    return list(validation_result)


def _normalise_validation_result(
    validation_result: (
        dict[str, Any]
        | list[Any]
        | str
        | None
    ),
    original_payload: dict[str, Any],
) -> tuple[dict[str, Any], list[Any]]:
    """
    Normalise validator output.

    Legacy validators may return only an error list.
    Configurable validators may also return the
    transformed record.
    """

    if (
        isinstance(validation_result, dict)
        and "errors" in validation_result
    ):
        transformed_record = validation_result.get(
            "record",
            original_payload,
        )

        if not isinstance(transformed_record, dict):
            raise ValueError(
                "Validator record must be a dictionary"
            )

        errors = _normalise_validation_errors(
            validation_result.get("errors")
        )

        return transformed_record, errors

    return (
        original_payload,
        _normalise_validation_errors(
            validation_result
        ),
    )

def process_file(
    file_location: str | Path,
    source_format: str,
    job_id: str,
    validation_config: dict[str, Any] | None = None,
    validator: Validator | None = None,
    batch_writer: BatchWriter | None = None,
    checkpoint_callback: CheckpointCallback | None = None,
    batch_size: int = 1000,
    start_batch: int = 1,
) -> dict[str, int]:
    """
    Process one file in bounded batches.

    Readers provide a format-neutral record envelope.
    Each record is either accepted or rejected.

    Only one batch is held for processing at a time.
    """

    if not job_id or not job_id.strip():
        raise ValueError(
            "job_id must not be empty"
        )

    if start_batch < 1:
        raise ValueError(
            "start_batch must be greater than or equal to 1"
        )

    processed_count = 0
    accepted_count = 0
    rejected_count = 0
    error_count = 0
    completed_batches = 0

    records = iterate_records(
        file_location=file_location,
        source_format=source_format,
        validation_config=validation_config,
    )

    # Ensure the record reader closes if processing fails.
    with closing(records):
        for batch_number, batch in enumerate(
            batch_records(
                records,
                batch_size=batch_size,
            ),
            start=1,
        ):
            if batch_number < start_batch:
                continue

            accepted_batch: list[dict[str, Any]] = []
            rejected_batch: list[dict[str, Any]] = []

            for item in batch:
                processed_count += 1

                errors = list(
                    item.get("parse_errors") or []
                )

                original_payload = item["payload"]
                record_data = original_payload

                if (
                    not errors
                    and validator is not None
                ):
                    validation_result = validator(
                        original_payload,
                        validation_config,
                    )

                    record_data, errors = (
                        _normalise_validation_result(
                            validation_result,
                            original_payload,
                        )
                    )

                if errors:
                    rejected_count += 1
                    error_count += len(errors)

                    rejected_record_data = (
                        original_payload
                        if isinstance(
                            original_payload,
                            dict,
                        )
                        else {
                            "raw_value": original_payload,
                        }
                    )

                    rejected_batch.append(
                        {
                            "record_index": item[
                                "record_index"
                            ],
                            "source_line": item[
                                "source_line"
                            ],
                            "record_data": rejected_record_data,
                            "errors": errors,
                        }
                    )

                else:
                    accepted_count += 1

                    accepted_batch.append(
                        {
                            "record_index": item[
                                "record_index"
                            ],
                            "source_line": item[
                                "source_line"
                            ],
                            "record_data": record_data,
                        }
                    )

            if batch_writer is not None:
                batch_writer(
                    job_id,
                    batch_number,
                    accepted_batch,
                    rejected_batch,
                )

            completed_batches = batch_number

            if checkpoint_callback is not None:
                checkpoint_callback(
                    job_id,
                    batch_number,
                    processed_count,
                )

    return {
        "processed_count": processed_count,
        "accepted_count": accepted_count,
        "rejected_count": rejected_count,
        "error_count": error_count,
        "completed_batches": completed_batches,
    }
