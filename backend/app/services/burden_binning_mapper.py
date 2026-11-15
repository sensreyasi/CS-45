"""Map supplied burden-bin annotations without recalculating scores."""

from decimal import Decimal

from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)

REQUIRED_TEXT_FIELDS = {
    "varId": "variant_id",
    "geneId": "ensembl_gene_id",
    "geneSymbol": "gene_symbol",
    "transcriptId": "transcript_id",
    "impact": "impact",
    "burdenBinId": "burden_bin_id",
    "datatype": "datatype",
}
OPTIONAL_TEXT_FIELDS = {
    "polyphen2HdivPred": "polyphen2_hdiv_pred",
    "polyphen2HvarPred": "polyphen2_hvar_pred",
    "proveanPred": "provean_pred",
    "siftPred": "sift_pred",
    "mutationtasterPred": "mutationtaster_pred",
    "lrtPred": "lrt_pred",
    "metalrPred": "metalr_pred",
    "fathmmPred": "fathmm_pred",
    "fathmmMklCodingPred": "fathmm_mkl_coding_pred",
    "metasvmPred": "metasvm_pred",
    "proteinChange": "protein_change",
    "lof": "lof",
}
NUMERIC_FIELDS = {
    "eigenPcRawCodingRankscore": "eigen_pc_raw_coding_rankscore",
    "dannRankscore": "dann_rankscore",
    "vest4Rankscore": "vest4_rankscore",
    "caddRawRankscore": "cadd_raw_rankscore",
    "mCapScore": "mcap_score",
    "gnomadGenomesPopmaxAf": "gnomad_genomes_popmax_af",
    "maf": "maf",
}


def _safe(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {key: _safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_safe(item) for item in value]
    return value


def map_burden_record(
    record, *, source_record_number, source_line, raw_line=None,
):
    """Preserve source identity; optional absence differs from explicit null."""
    if not isinstance(record, dict):
        raise TypeError("Expected one JSON object")

    errors = []
    values = {"record_fields_present": list(record)}
    allowed = (
        set(REQUIRED_TEXT_FIELDS)
        | set(OPTIONAL_TEXT_FIELDS)
        | set(NUMERIC_FIELDS)
        | {"consequenceTerms"}
    )

    def error(field, message, code="INVALID_BURDEN_FIELD"):
        errors.append({
            "reason_code": code,
            "field_path": field,
            "message": message,
        })

    for field in sorted(set(record) - allowed):
        error(field, "Unexpected source field", "UNKNOWN_FIELD")

    for field, target in REQUIRED_TEXT_FIELDS.items():
        value = record.get(field)
        if not isinstance(value, str) or not value.strip():
            error(field, "Expected non-empty text")
        else:
            values[target] = value

    for field, target in OPTIONAL_TEXT_FIELDS.items():
        value = record.get(field)
        if value is not None and not isinstance(value, str):
            error(field, "Expected text or null")
        else:
            values[target] = value

    for field, target in NUMERIC_FIELDS.items():
        value = record.get(field)
        if value is None:
            values[target] = None
        elif type(value) is int:
            values[target] = Decimal(value)
        elif isinstance(value, Decimal) and value.is_finite():
            values[target] = value
        else:
            error(field, "Expected finite Decimal or integer; floats forbidden")

    terms = record.get("consequenceTerms")
    if not isinstance(terms, list) or any(
        not isinstance(term, str) or not term.strip() for term in terms
    ):
        error("consequenceTerms", "Expected an array of non-empty text values")
    else:
        values["consequence_terms"] = list(terms)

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

    return TypedBatchRecord(
        source_record_number=source_record_number,
        source_line=source_line,
        values=values,
    )
