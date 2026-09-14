from collections.abc import Iterable, Iterator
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


class UnsupportedFileFormatError(ValueError):
    """Raised when the requested source format is not supported."""


def iterate_records(
    file_location: str | Path,
    source_format: str,
) -> Iterator[dict[str, Any]]:
    """
    Select the correct reader for the source format.

    JSON and NDJSON are supported here.
    CSV will be connected after the existing CSV
    implementation is refactored for chunked processing.
    """

    normalised_format = (
        source_format
        .strip()
        .lower()
        .lstrip(".")
    )
    
    if normalised_format == "csv":
        yield from iterate_csv_records(
            file_location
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