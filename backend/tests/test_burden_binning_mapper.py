"""Burden annotations retain exact values and source-field presence."""

from copy import deepcopy
from decimal import Decimal

import pytest

from app.services.burden_binning_mapper import map_burden_record
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)


@pytest.fixture
def row():
    return {
        "varId": "10:100147017:C:T",
        "geneId": "ENSG00000119943",
        "geneSymbol": "PYROXD2",
        "transcriptId": "ENST00000370575",
        "impact": "MODERATE",
        "burdenBinId": "0of5_1pct",
        "datatype": "TOPMed",
        "consequenceTerms": ["missense_variant", "splice_region_variant"],
        "maf": Decimal("0.00009514748"),
    }


def mapped(row, number=1):
    return map_burden_record(
        row, source_record_number=number, source_line=number + 1,
    )


def test_exact_values_order_and_lineage(row):
    result = mapped(row, 7)
    assert isinstance(result, TypedBatchRecord)
    assert result.source_record_number == 7
    assert result.source_line == 8
    assert result.values["maf"] == Decimal("0.00009514748")
    assert result.values["consequence_terms"] == row["consequenceTerms"]
    assert result.values["record_fields_present"] == list(row)


def test_absent_and_explicit_null_remain_distinguishable(row):
    absent = mapped(row)
    row["lof"] = None
    explicit = mapped(row)
    assert absent.values["lof"] is explicit.values["lof"] is None
    assert "lof" not in absent.values["record_fields_present"]
    assert "lof" in explicit.values["record_fields_present"]


@pytest.mark.parametrize("field", [
    "varId", "geneId", "geneSymbol", "transcriptId",
    "impact", "burdenBinId", "datatype",
])
def test_missing_required_identifiers_are_rejected(row, field):
    del row[field]
    result = mapped(row)
    assert isinstance(result, RejectedBatchRecord)
    assert any(error["field_path"] == field for error in result.errors)


@pytest.mark.parametrize("value", [
    0.1, True, Decimal("NaN"), Decimal("Infinity"), "0.1",
])
def test_invalid_numeric_input_is_rejected(row, value):
    row["maf"] = value
    result = mapped(row)
    assert isinstance(result, RejectedBatchRecord)
    assert any(error["field_path"] == "maf" for error in result.errors)


@pytest.mark.parametrize("value", [None, "missense_variant", [1], [""]])
def test_invalid_consequence_arrays_are_rejected(row, value):
    row["consequenceTerms"] = value
    assert isinstance(mapped(row), RejectedBatchRecord)


def test_empty_consequence_array_is_preserved(row):
    row["consequenceTerms"] = []
    result = mapped(row)
    assert isinstance(result, TypedBatchRecord)
    assert result.values["consequence_terms"] == []


def test_unknown_fields_are_rejected(row):
    row["unexpected"] = Decimal("0.123")
    result = mapped(row)
    assert isinstance(result, RejectedBatchRecord)
    assert result.record_data["source_record"]["unexpected"] == "0.123"
    assert any(
        error["reason_code"] == "UNKNOWN_FIELD" for error in result.errors
    )


def test_optional_prediction_requires_text_or_null(row):
    row["lof"] = 123
    assert isinstance(mapped(row), RejectedBatchRecord)


def test_source_and_array_are_not_mutated(row):
    original = deepcopy(row)
    result = mapped(row)
    assert row == original
    result.values["consequence_terms"].append("another")
    assert row == original


def test_repeated_annotations_keep_source_identity(row):
    first = mapped(row, 1)
    second = mapped(row, 2)
    assert first.values == second.values
    assert first.source_record_number != second.source_record_number


def test_non_object_input_is_rejected():
    with pytest.raises(TypeError, match="JSON object"):
        mapped([])
