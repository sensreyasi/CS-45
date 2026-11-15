"""Validate WES parents and ordered masks without recalculating statistics."""

from dataclasses import dataclass
from decimal import Decimal

from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)

PARENT_FIELDS = {
    "source": ("source_name", "text"),
    "phenotype": ("phenotype", "text"),
    "gene": ("gene_symbol", "text"),
    "pValue": ("pvalue", "decimal"),
    "beta": ("beta", "decimal"),
}
MASK_FIELDS = {
    "mask": ("mask_label", "text"),
    "pValue": ("pvalue", "decimal"),
    "beta": ("beta", "decimal"),
    "stdErr": ("std_err", "decimal"),
    "n": ("sample_size", "integer"),
    "combinedAF": ("combined_af", "decimal"),
    "singleVariants": ("single_variants", "integer"),
    "passingVariants": ("passing_variants", "integer"),
}


@dataclass(frozen=True)
class MappedWesRecord:
    parent: TypedBatchRecord
    masks: tuple[dict, ...]


def _safe(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {key: _safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_safe(item) for item in value]
    return value


def _value(value, kind):
    if kind == "text":
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Expected non-empty text")
        return value
    if kind == "integer":
        if type(value) is not int or not 0 <= value < 2**63:
            raise ValueError("Expected a non-negative BIGINT-compatible integer")
        return value
    if kind == "decimal":
        if type(value) is int:
            return Decimal(value)
        if isinstance(value, Decimal) and value.is_finite():
            return value
        raise ValueError("Expected a finite Decimal or integer; floats forbidden")
    raise ValueError("Unsupported WES field type")


def _fields(record, definitions, prefix, errors, *, extra_allowed=()):
    values = {}
    for field in sorted(set(record) - set(definitions) - set(extra_allowed)):
        errors.append({
            "reason_code": "UNKNOWN_FIELD",
            "field_path": f"{prefix}{field}",
            "message": "Unexpected source field",
        })
    for field, (target, kind) in definitions.items():
        try:
            values[target] = _value(record.get(field), kind)
        except ValueError as exc:
            errors.append({
                "reason_code": "INVALID_WES_FIELD",
                "field_path": f"{prefix}{field}",
                "message": str(exc),
            })
    return values


def map_wes_record(
    record, *, source_record_number, source_line, raw_line=None,
):
    """Accept all nested values atomically, retaining mask array order."""
    if not isinstance(record, dict):
        raise TypeError("Expected one JSON object")

    errors = []
    values = _fields(
        record, PARENT_FIELDS, "", errors, extra_allowed=("masks",)
    )
    masks = record.get("masks")
    mapped_masks = []

    if not isinstance(masks, list):
        errors.append({
            "reason_code": "INVALID_WES_MASKS",
            "field_path": "masks",
            "message": "Expected a mask array, including an empty array",
        })
    else:
        for index, mask in enumerate(masks, 1):
            prefix = f"masks[{index - 1}]"
            if not isinstance(mask, dict):
                errors.append({
                    "reason_code": "INVALID_WES_MASK",
                    "field_path": prefix,
                    "message": "Expected a mask object",
                })
                continue
            mapped = _fields(mask, MASK_FIELDS, prefix + ".", errors)
            mapped["mask_index"] = index
            mapped_masks.append(mapped)

    if errors:
        payload = {"source_record": _safe(record)}
        if raw_line is not None:
            payload["raw_line"] = raw_line.rstrip("\r\n")
        return RejectedBatchRecord(
            source_record_number=source_record_number,
            source_line=source_line,
            record_data=payload,
            errors=errors,
        )

    return MappedWesRecord(
        parent=TypedBatchRecord(
            source_record_number=source_record_number,
            source_line=source_line,
            values=values,
        ),
        masks=tuple(mapped_masks),
    )
