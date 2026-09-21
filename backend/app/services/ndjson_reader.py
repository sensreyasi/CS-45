import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any


class NDJSONParseError(ValueError):
    """Raised when an NDJSON file cannot be read safely."""


def iterate_ndjson_records(
    file_location: str | Path
) -> Iterator[dict[str, Any]]:
    """
    Read an NDJSON file one non-empty line at a time.

    Each non-empty line must contain one JSON object.

    Blank lines are ignored.
    Physical source line numbers are preserved.
    """

    path = Path(file_location)

    if not path.exists():
        raise NDJSONParseError(
            f"NDJSON file does not exist: {path.name}"
        )

    record_index = 0

    try:
        with path.open(
            "r",
            encoding="utf-8-sig"
        ) as file:

            for source_line, raw_line in enumerate(
                file,
                start=1
            ):
                line = raw_line.strip()

                if not line:
                    continue

                record_index += 1

                try:
                    payload = json.loads(line)

                except json.JSONDecodeError:
                    yield {
                        "record_index": record_index,
                        "source_line": source_line,
                        "payload": None,
                        "parse_errors": [
                            {
                                "field_path": None,
                                "reason_code": "PARSE_ERROR",
                                "message": (
                                    "Invalid JSON on "
                                    f"line {source_line}"
                                ),
                            }
                        ],
                    }

                    continue

                if not isinstance(payload, dict):
                    yield {
                        "record_index": record_index,
                        "source_line": source_line,
                        "payload": payload,
                        "parse_errors": [
                            {
                                "field_path": None,
                                "reason_code": (
                                    "UNSUPPORTED_STRUCTURE"
                                ),
                                "message": (
                                    "NDJSON record must "
                                    "be a JSON object"
                                ),
                            }
                        ],
                    }

                    continue

                yield {
                    "record_index": record_index,
                    "source_line": source_line,
                    "payload": payload,
                    "parse_errors": [],
                }

    except UnicodeDecodeError as error:
        raise NDJSONParseError(
            "NDJSON file is not valid UTF-8"
        ) from error