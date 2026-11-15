"""GWAS mapping preserves precision, missingness and source identity."""

from decimal import Decimal

import pytest

from app.services.gwas_tsv_mapper import map_gwas_record
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)


@pytest.fixture
def row():
    return {
        "alt": "A",
        "beta": "-0.1721",
        "chromosome": "10",
        "n": "1723019.9999999998",
        "pValue": "8.121e-100",
        "phenotype": "T2D",
        "position": "10000325",
        "reference": "G",
        "stdErr": "1.0969",
        "varId": "10:10000325:G:A",
    }


def mapped(row, number=1):
    return map_gwas_record(
        row, source_record_number=number, source_line=number + 1
    )


def test_exact_decimals_and_original_sample_size(row):
    original = dict(row)
    result = mapped(row)
    assert isinstance(result, TypedBatchRecord)
    assert result.values["sample_size"] == Decimal("1723019.9999999998")
    assert result.values["sample_size_source"] == row["n"]
    assert result.values["pvalue"] == Decimal("8.121e-100")
    assert result.values["beta"] == Decimal("-0.1721")
    assert result.values["position"] == 10000325
    assert row == original


@pytest.mark.parametrize("field", ["beta", "n", "pValue", "stdErr"])
def test_missing_numeric_values_become_null(row, field):
    row[field] = "NA"
    result = mapped(row)
    assert isinstance(result, TypedBatchRecord)
    target = {
        "beta": "beta", "n": "sample_size",
        "pValue": "pvalue", "stdErr": "std_err",
    }[field]
    assert result.values[target] is None
    if field == "n":
        assert result.values["sample_size_source"] == "NA"


@pytest.mark.parametrize("value", ["invalid", "Infinity", "-Infinity"])
def test_invalid_numeric_values_are_rejected(row, value):
    row["beta"] = value
    result = mapped(row)
    assert isinstance(result, RejectedBatchRecord)
    assert any(error["field_path"] == "beta" for error in result.errors)


@pytest.mark.parametrize("position", [
    "0", "-1", "1.5", "9223372036854775808", "NA",
])
def test_invalid_positions_are_rejected(row, position):
    row["position"] = position
    result = mapped(row)
    assert isinstance(result, RejectedBatchRecord)
    assert any(
        error["reason_code"] == "INVALID_POSITION"
        for error in result.errors
    )


@pytest.mark.parametrize("field", [
    "alt", "chromosome", "phenotype", "reference", "varId",
])
def test_missing_identifiers_are_rejected(row, field):
    row[field] = ""
    result = mapped(row)
    assert isinstance(result, RejectedBatchRecord)
    assert any(error["field_path"] == field for error in result.errors)


def test_repeated_variant_ids_keep_source_identity(row):
    first = mapped(row, 1)
    second = mapped(row, 2)
    assert isinstance(first, TypedBatchRecord)
    assert isinstance(second, TypedBatchRecord)
    assert first.values == second.values
    assert first.source_record_number != second.source_record_number


def test_unknown_columns_are_not_silently_discarded(row):
    row["unexpected"] = "123"
    with pytest.raises(ValueError, match="headers"):
        mapped(row)


def test_preconverted_float_input_is_rejected(row):
    row["n"] = 9565.0
    with pytest.raises(TypeError, match="original strings"):
        mapped(row)
