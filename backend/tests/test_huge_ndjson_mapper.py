"""Scientific NDJSON mapping regression tests."""

import json
from decimal import Decimal

import pytest

from app.services.huge_ndjson_mapper import map_huge_record
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)


def common_record():
    return {
        "gene": "TEST",
        "chromosome": "2",
        "start": 100,
        "end": 200,
        "ensembl": "ENSG-TEST",
        "phenotype": "2hrG",
        "bf_common": 3,
    }


def rare_record():
    return {
        "gene": "RNF14",
        "phenotype": "2hrG",
        "pValue": Decimal("0.36312718816642"),
        "beta": Decimal("-1.0787"),
        "z": Decimal("0.9094224267127896"),
        "stdErr": Decimal("-1.1861374519859635"),
        "v": Decimal("1.406922055003754"),
        "bf_rare": Decimal("1.0"),
    }


def map_record(record, kind, number=1):
    return map_huge_record(
        record,
        target_kind=kind,
        source_record_number=number,
        source_line=number + 1,
    )


def test_common_optional_fields_are_null():
    result = map_record(common_record(), "huge_common")
    assert isinstance(result, TypedBatchRecord)
    assert result.values["causal_variant_id"] is None
    assert result.values["causal_coding"] is None
    assert result.values["bf_common"] == Decimal(3)


def test_common_preserves_false_booleans_and_small_decimal():
    source = common_record()
    source.update({
        "varIdCausal": "2:100:T:C",
        "pValueCausal": Decimal("8.121E-10"),
        "causalCoding": False,
        "causalNearest": False,
        "causalGWAS": True,
    })
    result = map_record(source, "huge_common")
    assert isinstance(result, TypedBatchRecord)
    assert result.values["causal_pvalue"] == Decimal("8.121E-10")
    assert result.values["causal_coding"] is False
    assert result.values["causal_nearest"] is False
    assert result.values["causal_gwas"] is True


def test_negative_standard_error_is_preserved():
    source = rare_record()
    result = map_record(source, "huge_rare")
    assert isinstance(result, TypedBatchRecord)
    assert result.values["std_err"] == source["stdErr"]
    assert result.values["beta"] == source["beta"]


@pytest.mark.parametrize("invalid", [
    0.1, True, Decimal("NaN"), Decimal("Infinity"), "0.1",
])
def test_invalid_numeric_types_are_rejected(invalid):
    source = rare_record()
    source["pValue"] = invalid
    result = map_record(source, "huge_rare")
    assert isinstance(result, RejectedBatchRecord)
    assert any(error["field_path"] == "pValue" for error in result.errors)


def test_rejection_payload_remains_json_serializable():
    source = rare_record()
    source["gene"] = ""
    result = map_record(source, "huge_rare")
    assert isinstance(result, RejectedBatchRecord)
    encoded = json.dumps(result.record_data)
    assert "-1.1861374519859635" in encoded


def test_unknown_fields_are_rejected():
    source = common_record()
    source["unexpected_statistic"] = 123
    result = map_record(source, "huge_common")
    assert isinstance(result, RejectedBatchRecord)
    assert any(
        error["reason_code"] == "UNKNOWN_FIELD"
        for error in result.errors
    )


def test_repeated_identifiers_keep_distinct_source_rows():
    source = {
        "chromosome": "2",
        "start": 100,
        "end": 200,
        "symbol": "TEST",
        "ensembl": "ENSG-TEST",
    }
    first = map_record(source, "gene_identifier_mapping", 1)
    second = map_record(source, "gene_identifier_mapping", 2)
    assert isinstance(first, TypedBatchRecord)
    assert isinstance(second, TypedBatchRecord)
    assert first.values == second.values
    assert first.source_record_number != second.source_record_number


def test_non_object_input_raises_type_error():
    with pytest.raises(TypeError, match="JSON object"):
        map_record([], "huge_common")
