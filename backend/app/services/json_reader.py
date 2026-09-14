import json
from pathlib import Path
from typing import Any, Iterator


class JSONParseError(ValueError):
    """Raised when a normal JSON document cannot be parsed."""


class JSONStructureError(ValueError):
    """Raised when the JSON document has an unsupported structure."""


def iterate_json_records(
    file_location: str | Path
) -> Iterator[dict[str, Any]]:
    """
    Read a normal JSON file and yield one record at a time.

    Expected Week 6 structure:
    [
        {...},
        {...}
    ]
    """

    path = Path(file_location)

    if not path.exists():
        raise JSONParseError(
            f"JSON file does not exist: {path.name}"
        )

    try:
        with path.open(
            "r",
            encoding="utf-8-sig"
        ) as file:
            try:
                document = json.load(file)
            except json.JSONDecodeError as error:
                raise JSONParseError(
                    "Malformed JSON document"
                ) from error

    except UnicodeDecodeError as error:
        raise JSONParseError(
            "JSON file is not valid UTF-8"
        ) from error

    if not isinstance(document, list):
        raise JSONStructureError(
            "Top-level JSON value must be an array of records"
        )

    for record_index, payload in enumerate(
        document,
        start=1
    ):
        if not isinstance(payload, dict):
            yield {
                "record_index": record_index,
                "source_line": None,
                "payload": payload,
                "parse_errors": [
                    {
                        "field_path": None,
                        "reason_code": "UNSUPPORTED_STRUCTURE",
                        "message": (
                            "JSON record must be an object"
                        ),
                    }
                ],
            }
            continue

        yield {
            "record_index": record_index,
            "source_line": None,
            "payload": payload,
            "parse_errors": [],
        }