import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any, TextIO


class JSONParseError(ValueError):
    """Raised when a normal JSON document cannot be parsed."""


class JSONStructureError(ValueError):
    """Raised when the JSON document has an unsupported structure."""


_READ_CHUNK_SIZE = 64 * 1024


def _iter_top_level_array(
    file: TextIO,
) -> Iterator[Any]:
    """
    Incrementally decode values from one top-level JSON array.

    This avoids loading the complete JSON document into memory.
    Memory usage is mainly bounded by the unread buffer and the
    largest individual JSON record being decoded.
    """

    decoder = json.JSONDecoder()

    buffer = ""
    position = 0
    eof = False

    def compact_buffer() -> None:
        nonlocal buffer, position

        if position:
            buffer = buffer[position:]
            position = 0

    def read_more() -> bool:
        nonlocal buffer, eof

        chunk = file.read(_READ_CHUNK_SIZE)

        if chunk == "":
            eof = True
            return False

        buffer += chunk
        return True

    def skip_whitespace() -> bool:
        nonlocal position

        while True:
            while (
                position < len(buffer)
                and buffer[position].isspace()
            ):
                position += 1

            if position < len(buffer):
                return True

            compact_buffer()

            if eof:
                return False

            if not read_more():
                return False

    if not read_more():
        raise JSONParseError(
            "Malformed JSON document"
        )

    if not skip_whitespace():
        raise JSONParseError(
            "Malformed JSON document"
        )

    if buffer[position] != "[":
        raise JSONStructureError(
            "Top-level JSON value must be an array of records"
        )

    position += 1

    first_item = True

    while True:
        if not skip_whitespace():
            raise JSONParseError(
                "Malformed JSON document"
            )

        if buffer[position] == "]":
            position += 1
            break

        if not first_item:
            if buffer[position] != ",":
                raise JSONParseError(
                    "Malformed JSON document"
                )

            position += 1

            if not skip_whitespace():
                raise JSONParseError(
                    "Malformed JSON document"
                )

            if buffer[position] == "]":
                raise JSONParseError(
                    "Malformed JSON document"
                )

        while True:
            try:
                payload, end_position = (
                    decoder.raw_decode(
                        buffer,
                        position,
                    )
                )

                break

            except json.JSONDecodeError as error:
                if eof:
                    raise JSONParseError(
                        "Malformed JSON document"
                    ) from error

                compact_buffer()

                if not read_more():
                    raise JSONParseError(
                        "Malformed JSON document"
                    ) from error

        position = end_position
        first_item = False

        yield payload

        if position > _READ_CHUNK_SIZE:
            compact_buffer()

    while True:
        if not skip_whitespace():
            return

        raise JSONParseError(
            "Malformed JSON document"
        )


def iterate_json_records(
    file_location: str | Path
) -> Iterator[dict[str, Any]]:
    """
    Read a normal JSON top-level array incrementally
    and yield one record at a time.
    """

    path = Path(file_location)

    if not path.exists():
        raise JSONParseError(
            f"JSON file does not exist: {path.name}"
        )

    try:
        with path.open(
            "r",
            encoding="utf-8-sig",
        ) as file:

            for record_index, payload in enumerate(
                _iter_top_level_array(file),
                start=1,
            ):

                if not isinstance(payload, dict):
                    yield {
                        "record_index": record_index,
                        "source_line": None,
                        "payload": payload,
                        "parse_errors": [
                            {
                                "field_path": None,
                                "reason_code": (
                                    "UNSUPPORTED_STRUCTURE"
                                ),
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

    except UnicodeDecodeError as error:
        raise JSONParseError(
            "JSON file is not valid UTF-8"
        ) from error