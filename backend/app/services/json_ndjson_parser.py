import json
from typing import Any

from app.services.format_neutral_output_service import (
    Validator,
    process_native_records,
)


class StructuredParseError(ValueError):
    """Raised when JSON or NDJSON input cannot be parsed."""

    pass


def _decode_content(content: bytes) -> str:
    if not content:
        raise StructuredParseError(
            "Uploaded document is empty."
        )

    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise StructuredParseError(
            "Uploaded document must contain valid UTF-8."
        ) from exc

    if not text.strip():
        raise StructuredParseError(
            "Uploaded document is empty."
        )

    return text


def _collect_columns(
    records: list[dict[str, Any]],
) -> list[str]:
    """
    Return unique object keys in first-seen order.
    """

    columns: list[str] = []
    seen: set[str] = set()

    for item in records:
        record = item["record"]

        for key in record:
            key_text = str(key)

            if key_text not in seen:
                seen.add(key_text)
                columns.append(key_text)

    return columns


def parse_json(
    content: bytes,
    filename: str,
) -> dict[str, Any]:
    """
    Parse a JSON object or array of objects.

    Source identity uses 1-based object numbers.
    """

    text = _decode_content(content)

    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        raise StructuredParseError(
            f"Invalid JSON document: {exc.msg}"
        ) from exc

    if isinstance(document, dict):
        raw_records = [document]

    elif isinstance(document, list):
        raw_records = document

    else:
        raise StructuredParseError(
            "JSON must contain an object "
            "or an array of objects."
        )

    records: list[dict[str, Any]] = []

    for record_number, record in enumerate(
        raw_records,
        start=1,
    ):
        if not isinstance(record, dict):
            raise StructuredParseError(
                "Every JSON record must be an object."
            )

        records.append(
            {
                "row_number": record_number,
                "record": record,
            }
        )

    columns = _collect_columns(records)

    return {
        "metadata": {
            "filename": filename,
            "file_size": len(content),
            "source_format": "json",
            "column_count": len(columns),
            "columns": columns,
            "record_count": len(records),
        },
        "records": records,
    }


def parse_ndjson(
    content: bytes,
    filename: str,
) -> dict[str, Any]:
    """
    Parse newline-delimited JSON.

    Source identity preserves the actual source line number.
    Blank lines are ignored.
    """

    text = _decode_content(content)

    records: list[dict[str, Any]] = []

    for line_number, raw_line in enumerate(
        text.splitlines(),
        start=1,
    ):
        if not raw_line.strip():
            continue

        try:
            record = json.loads(raw_line)
        except json.JSONDecodeError as exc:
            raise StructuredParseError(
                f"Invalid NDJSON on line {line_number}: "
                f"{exc.msg}"
            ) from exc

        if not isinstance(record, dict):
            raise StructuredParseError(
                f"NDJSON line {line_number} "
                "must contain a JSON object."
            )

        records.append(
            {
                "row_number": line_number,
                "record": record,
            }
        )

    if not records:
        raise StructuredParseError(
            "NDJSON does not contain any records."
        )

    columns = _collect_columns(records)

    return {
        "metadata": {
            "filename": filename,
            "file_size": len(content),
            "source_format": "ndjson",
            "column_count": len(columns),
            "columns": columns,
            "record_count": len(records),
        },
        "records": records,
    }


def process_json(
    content: bytes,
    filename: str,
    validator: Validator | None = None,
) -> dict[str, Any]:
    parsed = parse_json(
        content=content,
        filename=filename,
    )

    result = process_native_records(
        parsed["records"],
        validator=validator,
    )

    return {
        "metadata": parsed["metadata"],
        **result,
    }


def process_ndjson(
    content: bytes,
    filename: str,
    validator: Validator | None = None,
) -> dict[str, Any]:
    parsed = parse_ndjson(
        content=content,
        filename=filename,
    )

    result = process_native_records(
        parsed["records"],
        validator=validator,
    )

    return {
        "metadata": parsed["metadata"],
        **result,
    }
