"""Tests for Ravi's Week 10 controlled type conversion."""

from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from app.services.typed_value_converter import (
    convert_typed_value,
)


def test_integer_conversion():
    result = convert_typed_value(
        "21",
        target_type="integer",
    )

    assert result.success is True
    assert result.value == 21
    assert type(result.value) is int


def test_invalid_integer_has_stable_reason_code():
    result = convert_typed_value(
        "21.5",
        target_type="integer",
    )

    assert result.success is False
    assert result.reason_code == "INVALID_INTEGER"


def test_decimal_conversion_preserves_decimal_type():
    result = convert_typed_value(
        "12.340",
        target_type="decimal",
    )

    assert result.success is True
    assert result.value == Decimal("12.340")
    assert isinstance(result.value, Decimal)


def test_float_conversion():
    result = convert_typed_value(
        "0.125",
        target_type="float",
    )

    assert result.success is True
    assert result.value == 0.125
    assert type(result.value) is float


def test_boolean_conversion():
    true_result = convert_typed_value(
        "YES",
        target_type="boolean",
    )
    false_result = convert_typed_value(
        "no",
        target_type="boolean",
    )

    assert true_result.value is True
    assert false_result.value is False


def test_invalid_boolean_has_stable_reason_code():
    result = convert_typed_value(
        "sometimes",
        target_type="boolean",
    )

    assert result.success is False
    assert result.reason_code == "INVALID_BOOLEAN"


def test_iso_date_conversion():
    result = convert_typed_value(
        "2026-10-18",
        target_type="date",
    )

    assert result.success is True
    assert result.value == date(
        2026,
        10,
        18,
    )


def test_iso_timestamp_conversion():
    result = convert_typed_value(
        "2026-10-18T10:30:00Z",
        target_type="timestamp",
    )

    assert result.success is True
    assert result.value == datetime(
        2026,
        10,
        18,
        10,
        30,
        tzinfo=timezone.utc,
    )


def test_invalid_date_has_stable_reason_code():
    result = convert_typed_value(
        "18/10/2026",
        target_type="date",
    )

    assert result.success is False
    assert result.reason_code == "INVALID_DATE"


def test_blank_string_normalises_to_null():
    result = convert_typed_value(
        "   ",
        target_type="integer",
        trim_whitespace=True,
        blank_to_null=True,
    )

    assert result.success is True
    assert result.value is None


def test_whitespace_is_removed_before_conversion():
    result = convert_typed_value(
        "  42  ",
        target_type="integer",
    )

    assert result.success is True
    assert result.value == 42


def test_string_case_normalisation():
    result = convert_typed_value(
        "  Gene-AbC  ",
        target_type="string",
        case_normalisation="lower",
    )

    assert result.success is True
    assert result.value == "gene-abc"


def test_unknown_target_type_fails_safely():
    with pytest.raises(
        ValueError,
        match="Unsupported target type",
    ):
        convert_typed_value(
            "value",
            target_type="unsupported",
        )
