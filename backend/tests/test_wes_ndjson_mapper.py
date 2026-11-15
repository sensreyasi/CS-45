"""WES mapping preserves exact statistics and validates nested rows atomically."""

from copy import deepcopy
from decimal import Decimal

import pytest

from app.services.scientific_ndjson_processor import decode_scientific_object
from app.services.typed_batch_writer_contract import RejectedBatchRecord
from app.services.wes_ndjson_mapper import MappedWesRecord, map_wes_record


@pytest.fixture
def row():
    return {
        "source": "AMP T2D-GENES",
        "phenotype": "2hrG",
        "gene": "RNF14",
        "pValue": Decimal("0.36312718816642"),
        "beta": Decimal("-1.0787"),
        "masks": [{
            "mask": "5of5",
            "pValue": Decimal("0.08628544755042822"),
            "beta": Decimal("-1.0787"),
            "stdErr": Decimal("0.6288600000000001"),
            "n": 1655,
            "combinedAF": Decimal("0.0036254"),
            "singleVariants": 4,
            "passingVariants": 5,
        }],
    }


def mapped(row, raw_line=None):
    return map_wes_record(
        row, source_record_number=7, source_line=9, raw_line=raw_line,
    )


def test_exact_statistics_and_lineage(row):
    result = mapped(row)
    assert isinstance(result, MappedWesRecord)
    assert result.parent.source_record_number == 7
    assert result.parent.source_line == 9
    assert result.parent.values["pvalue"] == row["pValue"]
    assert result.parent.values["beta"] == row["beta"]
    assert result.masks[0]["std_err"] == Decimal("0.6288600000000001")
    assert result.masks[0]["sample_size"] == 1655
    assert result.masks[0]["combined_af"] == Decimal("0.0036254")


def test_empty_masks_are_valid(row):
    row["masks"] = []
    result = mapped(row)
    assert isinstance(result, MappedWesRecord)
    assert result.masks == ()


def test_repeated_mask_labels_preserve_order(row):
    second = deepcopy(row["masks"][0])
    second["beta"] = Decimal("-2.0")
    row["masks"].append(second)
    result = mapped(row)
    assert isinstance(result, MappedWesRecord)
    assert [mask["mask_index"] for mask in result.masks] == [1, 2]
    assert result.masks[1]["beta"] == Decimal("-2.0")


def test_missing_gene_rejection_preserves_raw_line():
    raw = (
        '{"source":"AMP T2D-GENES","phenotype":"2hrG","gene":NaN,'
        '"pValue":0.622,"beta":0.192,"masks":[]}'
    )
    result = mapped(decode_scientific_object(raw), raw_line=raw)
    assert isinstance(result, RejectedBatchRecord)
    assert result.record_data["raw_line"] == raw
    assert result.record_data["source_record"]["gene"] == "NaN"
    assert any(error["field_path"] == "gene" for error in result.errors)


@pytest.mark.parametrize("value", [
    0.1, Decimal("NaN"), Decimal("Infinity"), None,
])
def test_invalid_parent_numeric_value(row, value):
    row["beta"] = value
    assert isinstance(mapped(row), RejectedBatchRecord)


@pytest.mark.parametrize("value", [
    -1, 1.5, True, 2**63, None,
])
def test_invalid_mask_count_rejects_whole_parent(row, value):
    row["masks"][0]["n"] = value
    result = mapped(row)
    assert isinstance(result, RejectedBatchRecord)
    assert any(
        error["field_path"] == "masks[0].n" for error in result.errors
    )


@pytest.mark.parametrize("location", ["parent", "mask"])
def test_unknown_fields_are_not_discarded(row, location):
    target = row if location == "parent" else row["masks"][0]
    target["unexpected"] = 123
    result = mapped(row)
    assert isinstance(result, RejectedBatchRecord)
    assert any(
        error["reason_code"] == "UNKNOWN_FIELD" for error in result.errors
    )


@pytest.mark.parametrize("value", [None, {}, "invalid"])
def test_masks_must_be_an_array(row, value):
    row["masks"] = value
    assert isinstance(mapped(row), RejectedBatchRecord)


def test_missing_masks_are_rejected(row):
    del row["masks"]
    assert isinstance(mapped(row), RejectedBatchRecord)


def test_non_object_mask_is_rejected(row):
    row["masks"] = [None]
    assert isinstance(mapped(row), RejectedBatchRecord)


def test_source_is_not_mutated(row):
    original = deepcopy(row)
    mapped(row)
    assert row == original


def test_non_object_parent_is_rejected():
    with pytest.raises(TypeError, match="JSON object"):
        mapped([])
