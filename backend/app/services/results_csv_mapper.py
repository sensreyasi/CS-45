"""Map raw clustering Results CSV rows without scientific recalculation."""

from collections.abc import Mapping
from decimal import Decimal, InvalidOperation

from app.services.skipped_record_service import SkippedBatchRecord
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)

RAW_NUMERIC_FIELDS = {
    "pi": "pi",
    "standard_beta_hat": "standard_beta_hat",
    "beta_hat": "beta_hat",
    "k": "k",
    "scaled_k": "scaled_k",
    "psi": "psi",
    "k_psi_bg": "k_psi_bg",
    "beta": "beta",
    "beta_std": "beta_std",
    "beta/K": "beta_over_k",
    "scaled_beta": "scaled_beta",
    "beta_hat_from_LD": "beta_hat_from_ld",
    "StdErr": "std_err",
    "N": "sample_size",
    "pval": "pval",
    "PIP": "pip",
}

SKIP_FIELDS = (
    "position",
    "standard_beta_hat",
    "beta_hat",
    "pval",
)

REQUIRED_VALUES = {*SKIP_FIELDS, "N"}
REQUIRED_HEADERS = {
    "Trait",
    "cluster",
    "SNP",
    "position",
    *RAW_NUMERIC_FIELDS,
}

MISSING_TOKENS = {"", "na", "nan", "null", "none"}


def _missing(value: str) -> bool:
    return value.strip().casefold() in MISSING_TOKENS


def _decimal(value: str) -> Decimal:
    try:
        result = Decimal(value.strip())
    except InvalidOperation as exc:
        raise ValueError("Invalid decimal") from exc
    if not result.is_finite():
        raise ValueError("Non-finite decimal")
    return result


def map_raw_result(
    row: Mapping[str, str],
    *,
    gene_symbol: str,
    chromosome: str | None,
    source_record_number: int,
    source_line: int | None,
) -> TypedBatchRecord | RejectedBatchRecord | SkippedBatchRecord:
    """Classify one source row; gene context is supplied explicitly."""
    if not isinstance(gene_symbol, str) or not gene_symbol.strip():
        raise ValueError("Explicit gene context is required")

    if not REQUIRED_HEADERS.issubset(row):
        raise ValueError("Raw Results CSV is missing required headers")

    if any(not isinstance(value, str) for value in row.values()):
        raise ValueError("CSV fields must be original strings")

    if all(_missing(row[field]) for field in SKIP_FIELDS):
        return SkippedBatchRecord(
            source_record_number=source_record_number,
            source_line=source_line,
            reason_code="MISSING_GWAS_FIELDS",
            message="All four required GWAS source fields are missing",
        )

    errors = []
    values = {
        "gene_symbol": gene_symbol.strip(),
        "chromosome": chromosome,
        "sample_size_source": row["N"],
    }

    for source, target in (
        ("Trait", "phenotype"),
        ("cluster", "cluster_label"),
        ("SNP", "snp"),
    ):
        value = row[source]
        if _missing(value):
            errors.append({
                "reason_code": "REQUIRED_FIELD",
                "field_path": source,
                "message": f"Required field is missing: {source}",
            })
        else:
            values[target] = value

    for source, target in RAW_NUMERIC_FIELDS.items():
        value = row[source]
        if _missing(value):
            values[target] = None
            if source in REQUIRED_VALUES:
                errors.append({
                    "reason_code": "REQUIRED_FIELD",
                    "field_path": source,
                    "message": f"Required field is missing: {source}",
                })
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
            or position < 1
            or position > 9223372036854775807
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

GENE_SUMMARY_NUMERIC_FIELDS = {
    "mean_bg": "mean_bg",
    "cov_cluster": "cov_cluster",
    "beta_g": "beta_g",
    "StdErr": "std_err",
    "scaled_bg": "scaled_bg",
    "Log_pvalue": "log_pvalue",
    "Zscore": "zscore",
    "WES_BETA": "wes_beta",
    "WES_SE": "wes_se",
    "WES_zscore": "wes_zscore",
    "cpu_time": "cpu_time",
}

CLUSTER_TRAIT_NUMERIC_FIELDS = {
    "Log_pvalue": "log_pvalue",
    "beta_g": "beta_g",
    "scaled_bg": "scaled_bg",
    "mean_cluster": "mean_cluster",
    "cov_cluster": "cov_cluster",
    "Zscore": "zscore",
    "StdErr": "std_err",
}


def _map_summary_result(
    row: Mapping[str, str],
    *,
    numeric_fields: Mapping[str, str],
    source_record_number: int,
    source_line: int | None,
) -> TypedBatchRecord | RejectedBatchRecord:
    """Preserve supplied statistics without scientific recalculation."""
    required_headers = {"genes", "cluster", "Trait", *numeric_fields}
    if set(row) != required_headers:
        raise ValueError("Summary CSV headers do not match the selected profile")
    if any(not isinstance(value, str) for value in row.values()):
        raise ValueError("CSV fields must be original strings")

    values = {}
    errors = []
    for source, target in (
        ("genes", "gene_symbol"),
        ("cluster", "cluster_label"),
        ("Trait", "phenotype"),
    ):
        value = row[source]
        if _missing(value):
            errors.append({
                "reason_code": "REQUIRED_FIELD",
                "field_path": source,
                "message": f"Required field is missing: {source}",
            })
        else:
            values[target] = value

    for source, target in numeric_fields.items():
        value = row[source]
        if _missing(value):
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


def map_gene_summary(
    row: Mapping[str, str],
    *,
    source_record_number: int,
    source_line: int | None,
) -> TypedBatchRecord | RejectedBatchRecord:
    """Map GENE.csv to the gene-summary target."""
    return _map_summary_result(
        row,
        numeric_fields=GENE_SUMMARY_NUMERIC_FIELDS,
        source_record_number=source_record_number,
        source_line=source_line,
    )


def map_cluster_trait(
    row: Mapping[str, str],
    *,
    source_record_number: int,
    source_line: int | None,
) -> TypedBatchRecord | RejectedBatchRecord:
    """Map Gene_N_snps CSV to the cluster-trait target."""
    return _map_summary_result(
        row,
        numeric_fields=CLUSTER_TRAIT_NUMERIC_FIELDS,
        source_record_number=source_record_number,
        source_line=source_line,
    )
