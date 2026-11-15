"""NDJSON decoding must preserve scientific precision and object structure."""

from decimal import Decimal

import pytest

from app.services.scientific_ndjson_processor import decode_scientific_object


def test_decimal_precision_and_json_types_are_preserved():
    record = decode_scientific_object(
        '{"N":1723019.9999999998,"p":8.121e-10,'
        '"position":100,"flag":false,"missing":null}'
    )
    assert record["N"] == Decimal("1723019.9999999998")
    assert record["p"] == Decimal("8.121e-10")
    assert type(record["position"]) is int
    assert record["flag"] is False
    assert record["missing"] is None


@pytest.mark.parametrize("line", [
    '{"gene":"A","gene":"B"}',
    '{"nested":{"x":1,"x":2}}',
    '{"gene":',
])
def test_malformed_or_duplicate_key_objects_are_rejected(line):
    with pytest.raises(ValueError):
        decode_scientific_object(line)


@pytest.mark.parametrize("line", ['[]', '"text"', '123', 'null'])
def test_non_object_records_are_rejected(line):
    with pytest.raises(TypeError):
        decode_scientific_object(line)
