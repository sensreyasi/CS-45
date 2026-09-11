from collections.abc import Callable, Iterable, Mapping
from typing import Any


class FormatNeutralRecordError(ValueError):
    """Raised when a parsed source record is invalid."""

    pass


NativeRecord = Mapping[str, Any]

Validator = Callable[
    [Mapping[str, str]],
    Iterable[str] | str | None,
]


def _validation_text(
    value: Any,
) -> str:
    """
    Convert a native value only for validation.

    The original record is never changed.
    """

    if value is None:
        return ""

    return str(value)


def build_validation_view(
    record: NativeRecord,
) -> dict[str, str]:
    """
    Create a string-compatible view for the existing
    CSV validator while preserving the source record.
    """

    return {
        str(key): _validation_text(value)
        for key, value in record.items()
    }


def _normalise_errors(
    validation_result: Iterable[str] | str | None,
) -> list[str]:
    if isinstance(validation_result, str):
        values = [validation_result]
    else:
        values = list(validation_result or [])

    return [
        str(error).strip()
        for error in values
        if str(error).strip()
    ]


def process_native_records(
    records: list[dict[str, Any]],
    validator: Validator | None = None,
) -> dict[str, Any]:
    """
    Separate format-neutral records into accepted and
    rejected output while preserving native JSON values.

    Expected input item:

        {
            "row_number": 1,
            "record": {...}
        }

    row_number represents source identity:
    - CSV: source line number
    - JSON array: object index
    - NDJSON: source line number
    """

    accepted_records: list[dict[str, Any]] = []
    rejected_records: list[dict[str, Any]] = []

    for item in records:
        row_number = item.get("row_number")
        record = item.get(
            "record",
            item.get("record_data"),
        )

        if (
            not isinstance(row_number, int)
            or row_number < 1
        ):
            raise FormatNeutralRecordError(
                "Each record requires a positive row_number."
            )

        if not isinstance(record, Mapping):
            raise FormatNeutralRecordError(
                "Each record requires an object record."
            )

        # Copy only. Do not convert values.
        native_record = dict(record)

        validation_result = (
            validator(
                build_validation_view(
                    native_record
                )
            )
            if validator is not None
            else []
        )

        errors = _normalise_errors(
            validation_result
        )

        output_record = {
            "row_number": row_number,
            "record": native_record,
        }

        if errors:
            rejected_records.append(
                {
                    **output_record,
                    "errors": errors,
                }
            )
        else:
            accepted_records.append(
                output_record
            )

    total_records = len(records)

    return {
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
