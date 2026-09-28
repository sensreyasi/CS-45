"""Streaming TSV reader for bounded ingestion processing."""

import csv
from collections.abc import Iterator
from pathlib import Path
from typing import Any


class TSVParseError(ValueError):
    """Raised when a TSV file cannot be parsed safely."""


def iterate_tsv_records(
    file_location: str | Path,
) -> Iterator[dict[str, Any]]:
    """
    Read a TSV file one record at a time.

    The complete file is never loaded into memory.

    Blank physical lines are ignored while record_index
    remains sequential. source_line preserves the actual
    physical line number reported by the CSV parser.
    """

    path = Path(file_location)

    if not path.exists():
        raise TSVParseError(
            f"TSV file does not exist: {path.name}"
        )

    record_index = 0

    try:
        with path.open(
            "r",
            encoding="utf-8-sig",
            newline="",
        ) as file:
            reader = csv.reader(
                file,
                delimiter="\t",
                quotechar='"',
                strict=True,
            )

            header: list[str] | None = None

            # Locate the first non-blank physical record
            # and treat it as the header.
            for row in reader:
                if not row or all(
                    not value.strip()
                    for value in row
                ):
                    continue

                header = [
                    value.strip()
                    for value in row
                ]
                break

            if header is None:
                raise TSVParseError(
                    "TSV header is missing"
                )

            if not header or any(
                not column
                for column in header
            ):
                raise TSVParseError(
                    "TSV header contains an empty column name"
                )

            if len(header) != len(set(header)):
                raise TSVParseError(
                    "TSV header contains duplicate column names"
                )

            for row in reader:
                source_line = reader.line_num

                # Ignore completely blank lines.
                if not row or all(
                    not value.strip()
                    for value in row
                ):
                    continue

                record_index += 1

                if len(row) != len(header):
                    yield {
                        "record_index": record_index,
                        "source_line": source_line,
                        "payload": {
                            "raw_values": row,
                        },
                        "parse_errors": [
                            {
                                "field_path": None,
                                "reason_code": "PARSE_ERROR",
                                "message": (
                                    "TSV row has an unexpected "
                                    "number of columns"
                                ),
                            }
                        ],
                    }

                    continue

                payload = {
                    column: value.strip()
                    for column, value in zip(
                        header,
                        row,
                        strict=True,
                    )
                }

                yield {
                    "record_index": record_index,
                    "source_line": source_line,
                    "payload": payload,
                    "parse_errors": [],
                }

    except UnicodeDecodeError as error:
        raise TSVParseError(
            "TSV file is not valid UTF-8"
        ) from error

    except csv.Error as error:
        raise TSVParseError(
            f"Unable to read TSV file: {error}"
        ) from error
