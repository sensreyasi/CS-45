"""Map GWAS summary-statistics TSV without scientific recalculation."""

from decimal import Decimal, InvalidOperation

from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)

GWAS_TEXT_FIELDS = {
    "alt": "alternate_allele",
    "chromosome": "chromosome",
    "phenotype": "phenotype",
    "reference": "reference_allele",
    "varId": "variant_id",
}
GWAS_NUMERIC_FIELDS = {
    "beta": "beta",
    "n": "sample_size",
    "pValue": "pvalue",
    "stdErr": "std_err",
}
GWAS_HEADERS = {*GWAS_TEXT_FIELDS, *GWAS_NUMERIC_FIELDS, "position"}
MISSING_TOKENS = {"", "na", "nan", "null", "none"}


def _decimal(text):
    try:
        value = Decimal(text.strip())
    except InvalidOperation as exc:
        raise ValueError("Invalid decimal") from exc
    if not value.is_finite():
        raise ValueError("Non-finite decimal")
    return value


def map_gwas_record(
    row,
    *,
    source_record_number: int,
    source_line: int | None,
) -> TypedBatchRecord | RejectedBatchRecord:
    """Preserve one observation, including repeated variant identifiers."""
    if set(row) != GWAS_HEADERS:
        raise ValueError("GWAS TSV headers do not match the selected profile")
    if any(not isinstance(value, str) for value in row.values()):
        raise TypeError("TSV fields must be original strings")

    values = {"sample_size_source": row["n"]}
    errors = []

    for source, target in GWAS_TEXT_FIELDS.items():
        value = row[source]
        if value.strip().casefold() in MISSING_TOKENS:
            errors.append({
                "reason_code": "REQUIRED_FIELD",
                "field_path": source,
                "message": f"Required field is missing: {source}",
            })
        else:
            values[target] = value

    for source, target in GWAS_NUMERIC_FIELDS.items():
        value = row[source]
        if value.strip().casefold() in MISSING_TOKENS:
            values[target] = None
            continue
        try:
            values[target] = _decimal(value)
        except ValueError:
            errors.append({
                "reason_code": "INVALID_DECIMAL",
                "field_path": source,
                "message": f"Invalid finite decimal: {source}",
            })

    try:
        position = _decimal(row["position"])
        if (
            position != position.to_integral_value()
            or not 1 <= position <= 9223372036854775807
        ):
            raise ValueError("Invalid position")
        values["position"] = int(position)
    except ValueError:
        errors.append({
            "reason_code": "INVALID_POSITION",
            "field_path": "position",
            "message": "Position must be a positive BIGINT-compatible integer",
        })

    if errors:
        return RejectedBatchRecord(
            source_record_number=source_record_number,
            source_line=source_line,
            record_data=dict(row),
            errors=errors,
        )

    return TypedBatchRecord(
        source_record_number=source_record_number,
        source_line=source_line,
        values=values,
    )
