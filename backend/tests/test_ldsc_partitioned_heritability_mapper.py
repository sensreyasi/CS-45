"""Partitioned heritability preserves estimates, context and nullable biosamples."""

from decimal import Decimal

import pytest

from app.models.database_models import LdscPartitionedHeritabilityRecord
from app.services.huge_ndjson_mapper import (
    LDSC_PARTITIONED_HERITABILITY_FIELDS,
    map_huge_record,
)
from app.services.scientific_target_repository import TARGET_MODELS
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)


@pytest.fixture
def row():
    values = {
        field: Decimal("0.1234567890123456789")
        for field, (_, kind, _) in LDSC_PARTITIONED_HERITABILITY_FIELDS.items()
        if kind == "decimal"
    }
    values.update({
        "phenotype": "2hrG",
        "annotation": "accessible_chromatin",
        "tissue": "adipose_tissue",
        "biosample": "adipose_tissue",
        "ancestry": "EU",
        "coefficient_beta": Decimal("-4.1227205735809977E-7"),
    })
    return values


def mapped(row, number=1):
    return map_huge_record(
        row,
        target_kind="ldsc_partitioned_heritability",
        source_record_number=number,
        source_line=number + 1,
    )


def test_all_values_and_lineage_are_preserved(row):
    result = mapped(row, 7)
    assert isinstance(result, TypedBatchRecord)
    for field, (target, _, _) in LDSC_PARTITIONED_HERITABILITY_FIELDS.items():
        assert result.values[target] == row[field]
    assert result.source_record_number == 7
    assert result.source_line == 8


def test_null_biosample_is_preserved(row):
    row["biosample"] = None
    result = mapped(row)
    assert isinstance(result, TypedBatchRecord)
    assert result.values["biosample"] is None


@pytest.mark.parametrize("field", [
    "phenotype", "annotation", "tissue", "ancestry",
    "SNPs", "h2_beta", "pValue",
])
def test_missing_required_fields_are_rejected(row, field):
    del row[field]
    result = mapped(row)
    assert isinstance(result, RejectedBatchRecord)
    assert any(error["field_path"] == field for error in result.errors)


@pytest.mark.parametrize("value", [
    0.1, True, Decimal("NaN"), Decimal("Infinity"), "0.1",
])
def test_invalid_numeric_input_is_rejected(row, value):
    row["h2_beta"] = value
    assert isinstance(mapped(row), RejectedBatchRecord)


def test_scientific_estimates_are_not_clipped(row):
    row["h2_beta"] = Decimal("1.5451070814667924")
    row["enrichment_beta"] = Decimal("71.80752511333449")
    result = mapped(row)
    assert isinstance(result, TypedBatchRecord)
    assert result.values["h2_beta"] == row["h2_beta"]
    assert result.values["enrichment_beta"] == row["enrichment_beta"]


def test_unknown_fields_are_rejected(row):
    row["unexpected"] = "value"
    result = mapped(row)
    assert isinstance(result, RejectedBatchRecord)
    assert any(
        error["reason_code"] == "UNKNOWN_FIELD" for error in result.errors
    )


def test_repeated_context_keeps_source_identity(row):
    first = mapped(row, 1)
    second = mapped(row, 2)
    assert first.values == second.values
    assert first.source_record_number != second.source_record_number


def test_destination_is_registered():
    assert TARGET_MODELS["ldsc_partitioned_heritability"] is (
        LdscPartitionedHeritabilityRecord
    )
