"""Nearest-gene observations preserve supplied identifiers and lineage."""

import pytest

from app.models.database_models import NearestGeneRecord
from app.services.huge_ndjson_mapper import map_huge_record
from app.services.scientific_target_repository import TARGET_MODELS
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)


def mapped(record, number=1):
    return map_huge_record(
        record,
        target_kind="nearest_genes",
        source_record_number=number,
        source_line=number + 1,
    )


@pytest.fixture
def row():
    return {
        "varId": "10:100016209:A:G",
        "nearestGene": "ENSG00000230928",
    }


def test_preserves_identifiers_and_source_identity(row):
    result = mapped(row, 7)
    assert isinstance(result, TypedBatchRecord)
    assert result.values == {
        "variant_id": row["varId"],
        "ensembl_gene_id": row["nearestGene"],
    }
    assert result.source_record_number == 7
    assert result.source_line == 8


@pytest.mark.parametrize("field", ["varId", "nearestGene"])
@pytest.mark.parametrize("value", [None, "", "   ", 123, True, []])
def test_invalid_identifiers_are_rejected(row, field, value):
    row[field] = value
    result = mapped(row)
    assert isinstance(result, RejectedBatchRecord)
    assert any(error["field_path"] == field for error in result.errors)


@pytest.mark.parametrize("field", ["varId", "nearestGene"])
def test_absent_identifiers_are_rejected(row, field):
    del row[field]
    result = mapped(row)
    assert isinstance(result, RejectedBatchRecord)
    assert any(error["field_path"] == field for error in result.errors)


def test_unknown_fields_are_not_discarded(row):
    row["distance"] = 123
    result = mapped(row)
    assert isinstance(result, RejectedBatchRecord)
    assert any(
        error["reason_code"] == "UNKNOWN_FIELD"
        and error["field_path"] == "distance"
        for error in result.errors
    )
    assert result.record_data["distance"] == 123


def test_repeated_associations_keep_separate_source_identity(row):
    first = mapped(row, 1)
    second = mapped(row, 2)
    assert isinstance(first, TypedBatchRecord)
    assert isinstance(second, TypedBatchRecord)
    assert first.values == second.values
    assert first.source_record_number != second.source_record_number


def test_does_not_mutate_source(row):
    original = dict(row)
    mapped(row)
    assert row == original


def test_destination_is_registered():
    assert TARGET_MODELS["nearest_genes"] is NearestGeneRecord


def test_non_object_input_is_rejected():
    with pytest.raises(TypeError, match="JSON object"):
        mapped([])
