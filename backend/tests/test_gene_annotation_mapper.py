"""Gene annotations preserve source content and extraction failures."""

from copy import deepcopy

import pytest

from app.services.gene_annotation_mapper import map_gene_annotation
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)


@pytest.fixture
def record():
    return {
        "gene": "ACAP3",
        "function_summary": "Supplied function summary",
        "info": {
            "alternative_names": ["CENTB5"],
            "coding_sequence": "1:1227756-1244989",
            "length_bp": 17234,
            "assembly": "GRCh37",
            "gene_sources": ["Ensembl", "HGNC", "NCBI Gene"],
            "ensembl_gene_id": "ENSG00000131584",
            "hgnc_id": "16754",
            "entrezgene": "116983",
        },
        "extracted_at_unix": 1767878500,
        "uniprot_accession": "Q96P50",
    }


def mapped(record, key="ACAP3"):
    return map_gene_annotation(
        key,
        record,
        source_base_url="https://example.org/gene",
        source_record_number=7,
    )


def test_preserves_annotation_and_source_provenance(record):
    original = deepcopy(record)
    result = mapped(record)

    assert isinstance(result, TypedBatchRecord)
    assert result.source_record_number == 7
    assert result.source_line is None
    values = result.values
    assert values["source_gene_key"] == "ACAP3"
    assert values["ensembl_gene_id"] == "ENSG00000131584"
    assert values["source_assembly"] == "GRCh37"
    assert values["coding_sequence"] == "1:1227756-1244989"
    assert values["alternative_names"] == ["CENTB5"]
    assert values["hgnc_id"] == "16754"
    assert values["extracted_at_unix"] == 1767878500
    assert values["record_fields_present"] == list(record)
    assert values["info_fields_present"] == list(record["info"])
    assert record == original

    values["alternative_names"].append("NEW")
    assert record["info"]["alternative_names"] == ["CENTB5"]


def test_source_extraction_failure_is_accepted():
    source = {
        "gene": "AAED1",
        "function_summary": None,
        "info": {"raw_info_text": None},
        "extracted_at_unix": 1767878019,
        "error": "No MyGene.info hit found for symbol",
    }
    result = mapped(source, key="AAED1")

    assert isinstance(result, TypedBatchRecord)
    assert result.values["source_error"] == source["error"]
    assert result.values["ensembl_gene_id"] is None
    assert result.values["raw_info_text"] is None
    assert result.values["info_fields_present"] == ["raw_info_text"]


def test_absent_and_explicit_null_fields_remain_distinguishable(record):
    del record["uniprot_accession"]
    absent = mapped(record)
    record["uniprot_accession"] = None
    explicit_null = mapped(record)

    assert absent.values["uniprot_accession"] is None
    assert explicit_null.values["uniprot_accession"] is None
    assert "uniprot_accession" not in absent.values["record_fields_present"]
    assert "uniprot_accession" in explicit_null.values["record_fields_present"]


def test_empty_list_differs_from_absent_list(record):
    record["info"]["alternative_names"] = []
    empty = mapped(record)
    del record["info"]["alternative_names"]
    absent = mapped(record)

    assert empty.values["alternative_names"] == []
    assert absent.values["alternative_names"] is None
    assert "alternative_names" in empty.values["info_fields_present"]
    assert "alternative_names" not in absent.values["info_fields_present"]


def test_missing_ensembl_is_accepted_without_invented_identity(record):
    record["info"]["ensembl_gene_id"] = None
    result = mapped(record)
    assert isinstance(result, TypedBatchRecord)
    assert result.values["ensembl_gene_id"] is None
    assert result.values["gene_symbol"] == "ACAP3"


@pytest.mark.parametrize("value", [True, -1, 1.5, 2**63])
def test_invalid_timestamp_is_rejected(record, value):
    record["extracted_at_unix"] = value
    result = mapped(record)
    assert isinstance(result, RejectedBatchRecord)
    assert any(
        error["field_path"] == "extracted_at_unix"
        for error in result.errors
    )


@pytest.mark.parametrize("value", [True, -1, 1.5, 2**63])
def test_invalid_length_is_rejected(record, value):
    record["info"]["length_bp"] = value
    result = mapped(record)
    assert isinstance(result, RejectedBatchRecord)
    assert any(
        error["field_path"] == "info.length_bp"
        for error in result.errors
    )


@pytest.mark.parametrize("value", ["CENTB5", [123], {"alias": "CENTB5"}])
def test_invalid_list_types_are_rejected(record, value):
    record["info"]["alternative_names"] = value
    result = mapped(record)
    assert isinstance(result, RejectedBatchRecord)
    assert any(
        error["field_path"] == "info.alternative_names"
        for error in result.errors
    )


def test_gene_key_mismatch_is_rejected(record):
    result = mapped(record, key="OTHER")
    assert isinstance(result, RejectedBatchRecord)
    assert any(error["field_path"] == "gene" for error in result.errors)


@pytest.mark.parametrize("nested", [False, True])
def test_unknown_fields_are_not_silently_discarded(record, nested):
    container = record["info"] if nested else record
    container["unexpected"] = "value"
    result = mapped(record)
    assert isinstance(result, RejectedBatchRecord)
    assert any(
        "unexpected" in error["field_path"]
        for error in result.errors
    )
