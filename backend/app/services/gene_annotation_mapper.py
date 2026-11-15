"""Map supplied gene annotations without discarding extraction failures."""

from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)

RECORD_FIELDS = {
    "gene", "function_summary", "info", "extracted_at_unix",
    "uniprot_accession", "error",
}
INFO_FIELDS = {
    "alternative_names", "coding_sequence", "length_bp", "assembly",
    "gene_sources", "ensembl_gene_id", "hgnc_id", "entrezgene",
    "raw_info_text",
}
TEXT_FIELDS = {
    "coding_sequence": "coding_sequence",
    "assembly": "source_assembly",
    "ensembl_gene_id": "ensembl_gene_id",
    "hgnc_id": "hgnc_id",
    "entrezgene": "entrezgene",
    "raw_info_text": "raw_info_text",
}


def map_gene_annotation(
    gene_key,
    record,
    *,
    source_base_url,
    source_record_number,
):
    """Preserve original keys, nulls, lists, identifiers and source errors."""
    if not isinstance(gene_key, str) or not gene_key.strip():
        raise ValueError("Gene object key must be non-empty text")
    if not isinstance(record, dict):
        raise TypeError("Gene annotation must be an object")
    if not isinstance(source_base_url, str) or not source_base_url.strip():
        raise ValueError("Document source_base_url must be non-empty text")

    errors = []

    def error(field, message):
        errors.append({
            "reason_code": "INVALID_ANNOTATION",
            "field_path": field,
            "message": message,
        })

    for field in sorted(set(record) - RECORD_FIELDS):
        error(field, "Unknown annotation field")

    info = record.get("info")
    if not isinstance(info, dict):
        error("info", "Expected an info object")
        info = {}

    for field in sorted(set(info) - INFO_FIELDS):
        error(f"info.{field}", "Unknown annotation info field")

    gene = record.get("gene")
    if not isinstance(gene, str) or not gene.strip():
        error("gene", "Expected non-empty gene text")
    elif gene != gene_key:
        error("gene", "Gene value does not match its document key")

    extracted = record.get("extracted_at_unix")
    if type(extracted) is not int or not 0 <= extracted < 2**63:
        error("extracted_at_unix", "Expected a non-negative BIGINT timestamp")

    values = {
        "source_gene_key": gene_key,
        "gene_symbol": gene,
        "source_base_url": source_base_url,
        "extracted_at_unix": extracted,
        "record_fields_present": list(record),
        "info_fields_present": list(info),
    }

    for source, target in (
        ("function_summary", "function_summary"),
        ("uniprot_accession", "uniprot_accession"),
        ("error", "source_error"),
    ):
        value = record.get(source)
        if value is not None and not isinstance(value, str):
            error(source, "Expected text or null")
        values[target] = value

    for source, target in TEXT_FIELDS.items():
        value = info.get(source)
        if value is not None and not isinstance(value, str):
            error(f"info.{source}", "Expected text or null")
        values[target] = value

    for field in ("alternative_names", "gene_sources"):
        value = info.get(field)
        if value is not None and (
            not isinstance(value, list)
            or any(not isinstance(item, str) for item in value)
        ):
            error(f"info.{field}", "Expected an array of text or null")
        values[field] = list(value) if isinstance(value, list) else value

    length = info.get("length_bp")
    if length is not None and (
        type(length) is not int or not 0 <= length < 2**63
    ):
        error("info.length_bp", "Expected a non-negative BIGINT or null")
    values["length_bp"] = length

    if errors:
        return RejectedBatchRecord(
            source_record_number=source_record_number,
            source_line=None,
            record_data={"gene_key": gene_key, "record": record},
            errors=errors,
        )

    return TypedBatchRecord(
        source_record_number=source_record_number,
        source_line=None,
        values=values,
    )
