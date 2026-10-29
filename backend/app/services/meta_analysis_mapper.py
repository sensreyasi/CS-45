"""Map meta-analysis NDJSON with explicit context and exact sample sizes."""

import json

from app.services.huge_ndjson_mapper import _json_safe, _typed_value
from app.services.scientific_ndjson_decoder import decode_scientific_object
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)

COMMON_FIELDS = {
    "varId": ("variant_id", "text"),
    "chromosome": ("chromosome", "text"),
    "position": ("position", "integer"),
    "reference": ("reference_allele", "text"),
    "alt": ("alternate_allele", "text"),
    "phenotype": ("phenotype", "text"),
    "beta": ("beta", "decimal"),
    "stdErr": ("std_err", "decimal"),
    "pValue": ("pvalue", "decimal"),
    "n": ("sample_size", "decimal"),
}
CLUMP_FIELDS = {
    "clump": ("clump_label", "integer"),
    "clumpStart": ("clump_start", "integer"),
    "clumpEnd": ("clump_end", "integer"),
    "freqType": ("freq_type", "text"),
    "inMetaTypes": ("in_meta_types", "text"),
    "metaType": ("meta_type", "text"),
    "paramType": ("param_type", "text"),
    "leadSNP": ("lead_snp", "boolean"),
    "alignment": ("alignment", "decimal"),
}
META_KINDS = {"meta_analysis_specific", "meta_analysis_clumped"}


def map_meta_analysis_line(
    line, *, target_kind, ancestry, meta_type_context,
    source_record_number, source_line,
):
    """Validate one source row; never derive context from filesystem paths."""
    if target_kind not in META_KINDS:
        raise ValueError("Unsupported meta-analysis target kind")
    for name, value in (
        ("ancestry", ancestry), ("meta_type_context", meta_type_context),
    ):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Explicit {name} context is required")

    record = decode_scientific_object(line)
    # Preserve numeric lexemes separately; no float conversion is performed.
    tokens = json.loads(line, parse_float=str, parse_int=str)
    fields = dict(COMMON_FIELDS)
    if target_kind == "meta_analysis_clumped":
        fields.update(CLUMP_FIELDS)

    errors = []
    values = {
        "ancestry": ancestry,
        "meta_type_context": meta_type_context,
    }

    def error(field, message):
        errors.append({
            "reason_code": "INVALID_META_FIELD",
            "field_path": field,
            "message": message,
        })

    for field in sorted(set(record) - set(fields)):
        error(field, "Unexpected source field")

    for field, (target, kind) in fields.items():
        try:
            values[target] = _typed_value(record.get(field), kind)
        except ValueError as exc:
            error(field, str(exc))

    if "position" in values and values["position"] < 1:
        error("position", "Position must be positive")

    if "sample_size" in values:
        token = tokens.get("n")
        if not isinstance(token, str):
            error("n", "Expected a JSON number")
        else:
            values["sample_size_source"] = token

    if target_kind == "meta_analysis_clumped":
        start = values.get("clump_start")
        end = values.get("clump_end")
        if start is not None and end is not None and (start < 1 or end < start):
            error("clumpStart", "Invalid supplied clump boundaries")
        if "meta_type" in values and values["meta_type"] != meta_type_context:
            error("metaType", "Source metaType disagrees with explicit context")

    if errors:
        return RejectedBatchRecord(
            source_record_number=source_record_number,
            source_line=source_line,
            record_data={
                "source_record": _json_safe(record),
                "raw_line": line.rstrip("\r\n"),
            },
            errors=errors,
        )

    return TypedBatchRecord(
        source_record_number=source_record_number,
        source_line=source_line,
        values=values,
    )
