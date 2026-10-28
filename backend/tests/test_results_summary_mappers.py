"""Scientific summary mapping preserves source values and missingness."""

from decimal import Decimal

import pytest

from app.services.results_csv_mapper import (
    CLUSTER_TRAIT_NUMERIC_FIELDS,
    GENE_SUMMARY_NUMERIC_FIELDS,
    map_cluster_trait,
    map_gene_summary,
)
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)


@pytest.fixture(params=[
    (map_gene_summary, GENE_SUMMARY_NUMERIC_FIELDS),
    (map_cluster_trait, CLUSTER_TRAIT_NUMERIC_FIELDS),
])
def summary_case(request):
    mapper, fields = request.param
    row = {
        "genes": "ACAP3",
        "cluster": "0.0",
        "Trait": "TEST",
        **{name: "-0.00039384942909095313" for name in fields},
    }
    return mapper, fields, row


def test_preserves_exact_values_and_source_row(summary_case):
    mapper, fields, row = summary_case
    original = dict(row)

    result = mapper(row, source_record_number=3, source_line=4)

    assert isinstance(result, TypedBatchRecord)
    assert result.source_record_number == 3
    assert result.source_line == 4
    assert result.values["gene_symbol"] == "ACAP3"
    assert result.values["cluster_label"] == "0.0"
    assert result.values["phenotype"] == "TEST"
    for target in fields.values():
        assert result.values[target] == Decimal("-0.00039384942909095313")
    assert row == original


def test_missing_statistics_become_null_not_skipped(summary_case):
    mapper, fields, row = summary_case
    for source in fields:
        row[source] = "NaN"

    result = mapper(row, source_record_number=1, source_line=2)

    assert isinstance(result, TypedBatchRecord)
    assert all(result.values[target] is None for target in fields.values())


@pytest.mark.parametrize("invalid", ["invalid", "Infinity", "-Infinity"])
def test_invalid_statistics_are_rejected(summary_case, invalid):
    mapper, fields, row = summary_case
    source = next(iter(fields))
    row[source] = invalid

    result = mapper(row, source_record_number=1, source_line=2)

    assert isinstance(result, RejectedBatchRecord)
    assert any(
        error["reason_code"] == "INVALID_DECIMAL"
        and error["field_path"] == source
        for error in result.errors
    )


@pytest.mark.parametrize("field", ["genes", "cluster", "Trait"])
def test_missing_identifiers_are_rejected(summary_case, field):
    mapper, _, row = summary_case
    row[field] = ""

    result = mapper(row, source_record_number=1, source_line=2)

    assert isinstance(result, RejectedBatchRecord)
    assert any(error["field_path"] == field for error in result.errors)


def test_unknown_columns_are_not_silently_discarded(summary_case):
    mapper, _, row = summary_case
    row["unexpected_statistic"] = "123"

    with pytest.raises(ValueError, match="headers"):
        mapper(row, source_record_number=1, source_line=2)
