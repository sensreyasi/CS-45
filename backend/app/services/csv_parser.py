import csv
from collections.abc import Callable, Iterable, Iterator
from io import StringIO
from pathlib import Path
from typing import Any

from app.services.record_validator import (
    CSVValidationError,
    validate_required_columns,
)

Record = dict[str, str]
Validator = Callable[
    [Record],
    Iterable[str] | str | None,
]


class CSVParseError(ValueError):
    """Raised when an uploaded CSV file cannot be parsed."""


def parse_csv(
    content: bytes,
    filename: str,
) -> dict[str, Any]:
    """Read CSV bytes and return records with basic metadata."""

    if not content:
        raise CSVParseError(
            "CSV file is empty"
        )

    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise CSVParseError(
            "CSV file is not valid UTF-8"
        ) from error

    if not text.strip():
        raise CSVParseError(
            "CSV file is empty"
        )

    try:
        reader = csv.DictReader(
            StringIO(
                text,
                newline="",
            )
        )

        if reader.fieldnames is None:
            raise CSVParseError(
                "CSV header is missing"
            )

        columns = [
            column.strip()
            for column in reader.fieldnames
        ]

        if not columns or any(
            not column
            for column in columns
        ):
            raise CSVParseError(
                "CSV header contains an empty column name"
            )

        if len(columns) != len(set(columns)):
            raise CSVParseError(
                "CSV header contains duplicate column names"
            )

        validate_required_columns(
            columns
        )

        reader.fieldnames = columns

        records: list[dict[str, Any]] = []

        for row_number, row in enumerate(
            reader,
            start=2,
        ):
            if (
                None in row
                or any(
                    value is None
                    for value in row.values()
                )
            ):
                raise CSVParseError(
                    f"CSV row {row_number} has an "
                    "unexpected number of columns"
                )

            record = {
                key: value.strip()
                for key, value in row.items()
            }

            records.append(
                {
                    "row_number": row_number,
                    "record": record,
                }
            )

    except csv.Error as error:
        raise CSVParseError(
            f"Unable to read CSV file: {error}"
        ) from error

    metadata = {
        "filename": filename,
        "file_size": len(content),
        "column_count": len(columns),
        "columns": columns,
        "record_count": len(records),
    }

    return {
        "metadata": metadata,
        "records": records,
    }


def process_csv(
    content: bytes,
    filename: str,
    validator: Validator | None = None,
) -> dict[str, Any]:
    """
    Parse a CSV and separate accepted and rejected records.

    The validator must return no errors for a valid record,
    or one or more error messages for an invalid record.
    """

    parsed = parse_csv(
        content=content,
        filename=filename,
    )

    accepted_records: list[dict[str, Any]] = []
    rejected_records: list[dict[str, Any]] = []

    for item in parsed["records"]:
        record = item["record"]

        validation_result = (
            validator(record)
            if validator is not None
            else []
        )

        if isinstance(
            validation_result,
            str,
        ):
            errors = [
                validation_result
            ]
        else:
            errors = list(
                validation_result or []
            )

        errors = [
            str(error).strip()
            for error in errors
            if str(error).strip()
        ]

        if errors:
            rejected_records.append(
                {
                    "row_number": item[
                        "row_number"
                    ],
                    "record": record,
                    "errors": errors,
                }
            )
        else:
            accepted_records.append(
                item
            )

    total_records = len(
        parsed["records"]
    )

    return {
        "metadata": parsed["metadata"],
        "total_records": total_records,
        "accepted_count": len(
            accepted_records
        ),
        "rejected_count": len(
            rejected_records
        ),
        "accepted_records": accepted_records,
        "rejected_records": rejected_records,
    }


def iterate_csv_records(
    file_location: str | Path,
    required_columns: list[str] | None = None,
) -> Iterator[dict[str, Any]]:
    """
    Read a CSV file one record at a time.

    This supports bounded processing without loading
    all CSV records into memory.
    """

    path = Path(
        file_location
    )

    if not path.exists():
        raise CSVParseError(
            f"CSV file does not exist: {path.name}"
        )

    try:
        with path.open(
            "r",
            encoding="utf-8-sig",
            newline="",
        ) as file:
            reader = csv.DictReader(
                file
            )

            if reader.fieldnames is None:
                raise CSVParseError(
                    "CSV header is missing"
                )

            columns = [
                column.strip()
                for column in reader.fieldnames
            ]

            if not columns or any(
                not column
                for column in columns
            ):
                raise CSVParseError(
                    "CSV header contains an "
                    "empty column name"
                )

            if len(columns) != len(set(columns)):
                raise CSVParseError(
                    "CSV header contains duplicate "
                    "column names"
                )

            if required_columns is None:
                validate_required_columns(
                    columns
                )
            else:
                available_columns = set(columns)
                missing_columns = [
                    column
                    for column in required_columns
                    if column not in available_columns
                ]

                if missing_columns:
                    missing = ", ".join(
                        missing_columns
                    )
                    raise CSVValidationError(
                        "CSV is missing required "
                        f"columns: {missing}"
                    )

            reader.fieldnames = columns

            for record_index, row in enumerate(
                reader,
                start=1,
            ):
                source_line = (
                    record_index + 1
                )

                if (
                    None in row
                    or any(
                        value is None
                        for value in row.values()
                    )
                ):
                    raise CSVParseError(
                        f"CSV row {source_line} has an "
                        "unexpected number of columns"
                    )

                record = {
                    key: value.strip()
                    for key, value in row.items()
                }

                yield {
                    "record_index": record_index,
                    "source_line": source_line,
                    "payload": record,
                    "parse_errors": [],
                }

    except UnicodeDecodeError as error:
        raise CSVParseError(
            "CSV file is not valid UTF-8"
        ) from error

    except csv.Error as error:
        raise CSVParseError(
            f"Unable to read CSV file: {error}"
        ) from error
