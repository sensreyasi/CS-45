"""Exact scientific JSON decoding, independent of ingestion processors."""

import json
from decimal import Decimal


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key")
        result[key] = value
    return result


def decode_scientific_object(line):
    """Parse decimals exactly and reject ambiguous duplicate object keys."""
    record = json.loads(
        line,
        parse_float=Decimal,
        parse_constant=Decimal,
        object_pairs_hook=_unique_object,
    )
    if not isinstance(record, dict):
        raise TypeError("Expected one JSON object per line")
    return record
