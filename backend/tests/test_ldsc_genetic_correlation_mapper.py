"""LDSC correlation mapping preserves supplied values and pair order."""

from decimal import Decimal

import pytest

from app.models.database_models import LdscGeneticCorrelationRecord
from app.services.huge_ndjson_mapper import map_huge_record
from app.services.scientific_target_repository import TARGET_MODELS
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)


@pytest.fixture
def row():
    return {
        "rg": Decimal("0.2646"),
        "stdErr": Decimal("0.556"),
        "pValue": Decimal("0.6341"),
        "phenotype": "2hrI",
        "other_phenotype": "2hrFFA",
        "ancestry": "EU",
        "project": "portal",
    }


def mapped(row, number=1):
    return map_huge_record(
        row,
        target_kind="ldsc_genetic_correlation",
        source_record_number=number,
        source_line=number + 1,
    )


def test_exact_values_and_lineage(row):
    result = mapped(row, 7)
    assert isinstance(result, TypedBatchRecord)
    assert result.values == {
        "rg": Decimal("0.2646"),
        "std_err": Decimal("0.556"),
        "pvalue": Decimal("0.6341"),
        "phenotype": "2hrI",
        "other_phenotype": "2hrFFA",
        "ancestry": "EU",
        "project": "portal",
    }
    assert result.source_record_number == 7
    assert result.source_line == 8


def test_pair_direction_is_not_reordered(row):
    row["phenotype"], row["other_phenotype"] = (
        row["other_phenotype"], row["phenotype"]
    )
    result = mapped(row)
    assert result.values["phenotype"] == "2hrFFA"
    assert result.values["other_phenotype"] == "2hrI"


@pytest.mark.parametrize("field", [
    "rg", "stdErr", "pValue", "phenotype",
    "other_phenotype", "ancestry", "project",
])
def test_missing_fields_are_rejected(row, field):
    del row[field]
    result = mapped(row)
    assert isinstance(result, RejectedBatchRecord)
    assert any(error["field_path"] == field for error in result.errors)


@pytest.mark.parametrize("value", [
    0.1, True, Decimal("NaN"), Decimal("Infinity"), "0.1",
])
def test_invalid_numeric_input_is_rejected(row, value):
    row["rg"] = value
    assert isinstance(mapped(row), RejectedBatchRecord)


def test_unknown_fields_are_not_discarded(row):
    row["unexpected"] = "value"
    result = mapped(row)
    assert isinstance(result, RejectedBatchRecord)
    assert any(
        error["reason_code"] == "UNKNOWN_FIELD" for error in result.errors
    )


def test_ancestry_context_is_preserved(row):
    row["ancestry"] = "Mixed"
    assert mapped(row).values["ancestry"] == "Mixed"


def test_repeated_observations_keep_source_identity(row):
    first = mapped(row, 1)
    second = mapped(row, 2)
    assert first.values == second.values
    assert first.source_record_number != second.source_record_number


def test_destination_is_registered():
    assert TARGET_MODELS["ldsc_genetic_correlation"] is (
        LdscGeneticCorrelationRecord
    )
