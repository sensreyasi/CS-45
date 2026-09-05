import math
from collections.abc import Iterable, Mapping


REQUIRED_COLUMNS = (
    "variant_id",
    "chromosome",
    "position",
    "p_value"
)


class CSVValidationError(ValueError):
    """Raised when the CSV structure fails validation."""


def validate_required_columns(
    columns: Iterable[str]
) -> None:
    """Reject a CSV that does not contain required columns."""

    available_columns = set(columns)

    missing_columns = [
        column
        for column in REQUIRED_COLUMNS
        if column not in available_columns
    ]

    if missing_columns:
        missing = ", ".join(missing_columns)

        raise CSVValidationError(
            f"CSV is missing required columns: {missing}"
        )


def validate_record(
    record: Mapping[str, str]
) -> list[str]:
    """Return clear validation errors for one CSV record."""

    errors: list[str] = []

    variant_id = (record.get("variant_id") or "").strip()
    chromosome = (record.get("chromosome") or "").strip()
    position_value = (record.get("position") or "").strip()
    p_value_text = (record.get("p_value") or "").strip()

    if not variant_id:
        errors.append("variant_id is required")

    if not chromosome:
        errors.append("chromosome is required")

    if not position_value:
        errors.append("position is required")
    else:
        try:
            position = int(position_value)
        except ValueError:
            errors.append("position must be integer")
        else:
            if position <= 0:
                errors.append(
                    "position must be greater than 0"
                )

    if not p_value_text:
        errors.append("p_value is required")
    else:
        try:
            p_value = float(p_value_text)
        except ValueError:
            errors.append("p_value must be numeric")
        else:
            if (
                not math.isfinite(p_value)
                or not 0 <= p_value <= 1
            ):
                errors.append(
                    "p_value must be between 0 and 1"
                )

    return errors