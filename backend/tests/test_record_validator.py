import pytest

from app.services.record_validator import (
    CSVValidationError,
    validate_record,
    validate_required_columns,
)


def make_valid_record() -> dict[str, str]:
    return {
        "variant_id": "rs1001",
        "chromosome": "1",
        "position": "12345",
        "p_value": "0.05",
    }


def test_accept_valid_record():
    errors = validate_record(make_valid_record())

    assert errors == []


@pytest.mark.parametrize("p_value", ["0", "1"])
def test_accept_p_value_boundaries(p_value):
    record = make_valid_record()
    record["p_value"] = p_value

    assert validate_record(record) == []


def test_reject_missing_variant_id_and_chromosome():
    record = make_valid_record()
    record["variant_id"] = ""
    record["chromosome"] = ""

    errors = validate_record(record)

    assert "variant_id is required" in errors
    assert "chromosome is required" in errors


@pytest.mark.parametrize(
    ("position", "expected_error"),
    [
        ("", "position is required"),
        ("hello", "position must be integer"),
        ("0", "position must be greater than 0"),
        ("-10", "position must be greater than 0"),
    ],
)
def test_reject_invalid_position(
    position,
    expected_error,
):
    record = make_valid_record()
    record["position"] = position

    assert expected_error in validate_record(record)


@pytest.mark.parametrize(
    ("p_value", "expected_error"),
    [
        ("", "p_value is required"),
        ("hello", "p_value must be numeric"),
        ("1.2", "p_value must be between 0 and 1"),
        ("-0.1", "p_value must be between 0 and 1"),
        ("nan", "p_value must be between 0 and 1"),
    ],
)
def test_reject_invalid_p_value(
    p_value,
    expected_error,
):
    record = make_valid_record()
    record["p_value"] = p_value

    assert expected_error in validate_record(record)


def test_accept_required_columns():
    validate_required_columns(
        [
            "variant_id",
            "chromosome",
            "position",
            "p_value",
        ]
    )


def test_reject_missing_required_columns():
    with pytest.raises(
        CSVValidationError,
        match=(
            "CSV is missing required columns: "
            "position, p_value"
        ),
    ):
        validate_required_columns(
            ["variant_id", "chromosome"]
        )
