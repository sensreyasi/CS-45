"""Nested annotation document validation and API array preservation."""

import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.schemas.target_profile import TypedTargetRecord
from app.services import gene_annotation_processor as processor


def write_document(tmp_path, content):
    path = tmp_path / "annotations.json"
    path.write_text(content, encoding="utf-8")
    return path


def test_valid_document_preserves_gene_order_and_nulls(tmp_path):
    document = {
        "source_base_url": "https://example.org/gene",
        "genes": {
            "GENE-B": {"gene": "GENE-B", "function_summary": None},
            "GENE-A": {"gene": "GENE-A", "info": {"alternative_names": []}},
        },
    }
    path = write_document(tmp_path, json.dumps(document))

    loaded = processor.load_annotation_document(path)

    assert list(loaded["genes"]) == ["GENE-B", "GENE-A"]
    assert loaded["genes"]["GENE-B"]["function_summary"] is None
    assert loaded["genes"]["GENE-A"]["info"]["alternative_names"] == []


@pytest.mark.parametrize("content", [
    '{"source_base_url":"x","genes":{"A":{},"A":{}}}',
    '{"source_base_url":"x","genes":{"A":{"gene":"A","gene":"B"}}}',
])
def test_duplicate_keys_are_rejected(tmp_path, content):
    with pytest.raises(ValueError, match="Duplicate"):
        processor.load_annotation_document(write_document(tmp_path, content))


@pytest.mark.parametrize("document", [
    {"source_base_url": "x", "genes": {}, "unexpected": 1},
    {"source_base_url": "x", "genes": {}},
    {"source_base_url": "x", "genes": []},
    {"source_base_url": None, "genes": {"A": {}}},
])
def test_invalid_document_shape_is_rejected(tmp_path, document):
    with pytest.raises(ValueError):
        processor.load_annotation_document(
            write_document(tmp_path, json.dumps(document))
        )


def test_non_object_document_is_rejected(tmp_path):
    with pytest.raises(TypeError):
        processor.load_annotation_document(write_document(tmp_path, "[]"))


def test_document_size_guard_is_enforced(tmp_path, monkeypatch):
    monkeypatch.setattr(processor, "MAX_ANNOTATION_DOCUMENT_BYTES", 8)
    path = write_document(tmp_path, " " * 9)
    with pytest.raises(ValueError, match="limit"):
        processor.load_annotation_document(path)


def test_nonstandard_numeric_constants_are_rejected(tmp_path):
    content = '{"source_base_url":"x","genes":{"A":{"value":NaN}}}'
    with pytest.raises(ValueError, match="Non-standard"):
        processor.load_annotation_document(write_document(tmp_path, content))


def test_typed_api_preserves_text_arrays_empty_arrays_and_null():
    record = TypedTargetRecord(
        job_id=uuid4(),
        source_record_number=1,
        source_line=None,
        schema_configuration_version_id=uuid4(),
        target_profile_version_id=uuid4(),
        values={
            "alternative_names": ["CENTB5"],
            "gene_sources": ["Ensembl", "HGNC"],
            "empty_names": [],
            "missing_names": None,
        },
        created_at=datetime.now(UTC),
    )

    values = json.loads(record.model_dump_json())["values"]
    assert values["alternative_names"] == ["CENTB5"]
    assert values["gene_sources"] == ["Ensembl", "HGNC"]
    assert values["empty_names"] == []
    assert values["missing_names"] is None
