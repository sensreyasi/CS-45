"""Map Huge NDJSON objects to scientific SQL fields without recalculation."""

from decimal import Decimal

from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)

# source: (target, type, required)
COMMON_FIELDS = {
    "gene": ("gene_symbol", "text", True),
    "chromosome": ("chromosome", "text", True),
    "start": ("start_position", "integer", True),
    "end": ("end_position", "integer", True),
    "ensembl": ("ensembl_id", "text", True),
    "phenotype": ("phenotype", "text", True),
    "bf_common": ("bf_common", "decimal", True),
    "varIdCausal": ("causal_variant_id", "text", False),
    "pValueCausal": ("causal_pvalue", "decimal", False),
    "consequenceImpact": ("consequence_impact", "text", False),
    "consequenceGeneId": ("consequence_gene_id", "text", False),
    "nearestGene": ("nearest_gene_id", "text", False),
    "causalCoding": ("causal_coding", "boolean", False),
    "causalNearest": ("causal_nearest", "boolean", False),
    "causalGWAS": ("causal_gwas", "boolean", False),
}

GENE_IDENTIFIER_FIELDS = {
    "chromosome": ("chromosome", "text", True),
    "start": ("start_position", "integer", True),
    "end": ("end_position", "integer", True),
    "symbol": ("gene_symbol", "text", True),
    "ensembl": ("ensembl_id", "text", True),
}

RARE_FIELDS = {
    "gene": ("gene_symbol", "text", True),
    "phenotype": ("phenotype", "text", True),
    "pValue": ("pvalue", "decimal", True),
    "beta": ("beta", "decimal", True),
    "z": ("z", "decimal", True),
    "stdErr": ("std_err", "decimal", True),
    "v": ("v", "decimal", True),
    "bf_rare": ("bf_rare", "decimal", True),
}

NEAREST_GENE_FIELDS = {
    "varId": ("variant_id", "text", True),
    "nearestGene": ("ensembl_gene_id", "text", True),
}

LDSC_GENETIC_CORRELATION_FIELDS = {
    "phenotype": ("phenotype", "text", True),
    "other_phenotype": ("other_phenotype", "text", True),
    "ancestry": ("ancestry", "text", True),
    "project": ("project", "text", True),
    "rg": ("rg", "decimal", True),
    "stdErr": ("std_err", "decimal", True),
    "pValue": ("pvalue", "decimal", True),
}

LDSC_PARTITIONED_HERITABILITY_FIELDS = {
    "phenotype": ("phenotype", "text", True),
    "annotation": ("annotation", "text", True),
    "tissue": ("tissue", "text", True),
    "biosample": ("biosample", "text", False),
    "ancestry": ("ancestry", "text", True),
    "SNPs": ("snps", "decimal", True),
    "h2_beta": ("h2_beta", "decimal", True),
    "h2_stdErr": ("h2_std_err", "decimal", True),
    "enrichment_beta": ("enrichment_beta", "decimal", True),
    "enrichment_stdErr": ("enrichment_std_err", "decimal", True),
    "coefficient_beta": ("coefficient_beta", "decimal", True),
    "coefficient_stdErr": ("coefficient_std_err", "decimal", True),
    "diff_beta": ("diff_beta", "decimal", True),
    "diff_stdErr": ("diff_std_err", "decimal", True),
    "pValue": ("pvalue", "decimal", True),
}

HUGE_FIELD_MAPS = {
    "ldsc_partitioned_heritability": LDSC_PARTITIONED_HERITABILITY_FIELDS,
    "ldsc_genetic_correlation": LDSC_GENETIC_CORRELATION_FIELDS,
    "nearest_genes": NEAREST_GENE_FIELDS,
    "huge_common": COMMON_FIELDS,
    "gene_identifier_mapping": GENE_IDENTIFIER_FIELDS,
    "huge_rare": RARE_FIELDS,
}


def _json_safe(value):
    """Keep rejection payloads JSON-compatible without float conversion."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    return value


def _typed_value(value, kind):
    if kind == "text":
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Expected non-empty text")
        return value
    if kind == "boolean":
        if type(value) is not bool:
            raise ValueError("Expected a JSON boolean")
        return value
    if kind == "integer":
        if type(value) is not int or not -(2**63) <= value < 2**63:
            raise ValueError("Expected a BIGINT-compatible JSON integer")
        return value
    if kind == "decimal":
        if type(value) is int:
            return Decimal(value)
        if isinstance(value, Decimal) and value.is_finite():
            return value
        raise ValueError("Expected a finite Decimal or integer; floats are forbidden")
    raise ValueError("Unsupported field type")


def map_huge_record(
    record,
    *,
    target_kind: str,
    source_record_number: int,
    source_line: int | None,
) -> TypedBatchRecord | RejectedBatchRecord:
    """Preserve row identity; never deduplicate by gene or Ensembl ID."""
    fields = HUGE_FIELD_MAPS.get(target_kind)
    if fields is None:
        raise ValueError("Unsupported Huge target kind")
    if not isinstance(record, dict):
        raise TypeError("Expected one JSON object")

    errors = []
    values = {}

    for source in sorted(set(record) - set(fields)):
        errors.append({
            "reason_code": "UNKNOWN_FIELD",
            "field_path": source,
            "message": "Source field is not defined by the selected target",
        })

    for source, (target, kind, required) in fields.items():
        value = record.get(source)
        if value is None:
            values[target] = None
            if required:
                errors.append({
                    "reason_code": "REQUIRED_FIELD",
                    "field_path": source,
                    "message": f"Required field is missing: {source}",
                })
            continue

        try:
            values[target] = _typed_value(value, kind)
        except ValueError as exc:
            errors.append({
                "reason_code": "INVALID_SOURCE_TYPE",
                "field_path": source,
                "message": str(exc),
            })

    if errors:
        return RejectedBatchRecord(
            source_record_number=source_record_number,
            source_line=source_line,
            record_data=_json_safe(record),
            errors=errors,
        )

    return TypedBatchRecord(
        source_record_number=source_record_number,
        source_line=source_line,
        values=values,
    )
