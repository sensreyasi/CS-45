"""Meta-analysis mappings preserve source statistics and explicit context."""

import json
from decimal import Decimal

import pytest

from app.services.meta_analysis_mapper import map_meta_analysis_line
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)


@pytest.fixture
def row():
    return {
        "varId": "10:114752503:T:C",
        "chromosome": "10",
        "position": 114752503,
        "reference": "T",
        "alt": "C",
        "phenotype": "2hrG",
        "beta": 0.13,
        "stdErr": 0.025,
        "pValue": 2.755e-7,
        "n": 15234.0,
    }


def mapped(line, kind="meta_analysis_specific", **context):
    arguments = {
        "ancestry": "EU",
        "meta_type_context": "bottom-line",
        **context,
    }
    return map_meta_analysis_line(
        line,
        target_kind=kind,
        source_record_number=7,
        source_line=9,
        **arguments,
    )


def clumped(row):
    return {
        **row,
        "clump": 3,
        "clumpStart": 114752503,
        "clumpEnd": 114808903,
        "freqType": "common",
        "inMetaTypes": "bottom-line;min_p;largest",
        "metaType": "bottom-line",
        "paramType": "analysis",
        "leadSNP": False,
        "alignment": -1.0,
    }


def test_exact_sample_size_token_and_lineage(row):
    line = json.dumps(row).replace("15234.0", "1.523400e4")
    result = mapped(line)
    assert isinstance(result, TypedBatchRecord)
    assert result.values["sample_size"] == Decimal("15234.00")
    assert result.values["sample_size_source"] == "1.523400e4"
    assert result.values["ancestry"] == "EU"
    assert result.source_record_number == 7
    assert result.source_line == 9


def test_high_precision_numeric_tokens_are_preserved(row):
    line = json.dumps(row).replace("0.13", "0.123456789012345678901")
    result = mapped(line)
    assert result.values["beta"] == Decimal("0.123456789012345678901")


def test_clumped_values_are_not_recalculated(row):
    result = mapped(json.dumps(clumped(row)), "meta_analysis_clumped")
    assert isinstance(result, TypedBatchRecord)
    assert result.values["alignment"] == Decimal("-1.0")
    assert result.values["beta"] == Decimal("0.13")
    assert result.values["lead_snp"] is False
    assert result.values["in_meta_types"] == "bottom-line;min_p;largest"


@pytest.mark.parametrize("field", [
    "varId", "chromosome", "position", "reference", "alt",
    "phenotype", "beta", "stdErr", "pValue", "n",
])
def test_missing_fields_are_rejected(row, field):
    del row[field]
    result = mapped(json.dumps(row))
    assert isinstance(result, RejectedBatchRecord)
    assert any(error["field_path"] == field for error in result.errors)


@pytest.mark.parametrize("value", [0, -1, 1.5, True, 2**63])
def test_invalid_positions_are_rejected(row, value):
    row["position"] = value
    assert isinstance(mapped(json.dumps(row)), RejectedBatchRecord)


@pytest.mark.parametrize("value", ["0.13", None, True])
def test_invalid_numeric_types_are_rejected(row, value):
    row["beta"] = value
    assert isinstance(mapped(json.dumps(row)), RejectedBatchRecord)


@pytest.mark.parametrize("field", ["ancestry", "meta_type_context"])
def test_missing_explicit_context_is_rejected(row, field):
    with pytest.raises(ValueError, match="context"):
        mapped(json.dumps(row), **{field: ""})


def test_clump_bounds_are_validated(row):
    row = clumped(row)
    row["clumpEnd"] = row["clumpStart"] - 1
    assert isinstance(
        mapped(json.dumps(row), "meta_analysis_clumped"),
        RejectedBatchRecord,
    )


def test_source_meta_type_must_match_context(row):
    row = clumped(row)
    row["metaType"] = "different"
    assert isinstance(
        mapped(json.dumps(row), "meta_analysis_clumped"),
        RejectedBatchRecord,
    )


def test_lead_snp_requires_json_boolean(row):
    row = clumped(row)
    row["leadSNP"] = "false"
    assert isinstance(
        mapped(json.dumps(row), "meta_analysis_clumped"),
        RejectedBatchRecord,
    )


def test_unknown_fields_are_rejected(row):
    row["unexpected"] = 123
    assert isinstance(mapped(json.dumps(row)), RejectedBatchRecord)


def test_duplicate_json_keys_are_rejected(row):
    line = json.dumps(row)
    line = line[:-1] + ', "n": 42}'
    with pytest.raises(ValueError, match="Duplicate"):
        mapped(line)
