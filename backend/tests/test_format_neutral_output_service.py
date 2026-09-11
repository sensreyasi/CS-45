from app.services.format_neutral_output_service import (
    build_validation_view,
    process_native_records,
)


def test_preserves_native_json_values():
    records = [
        {
            "row_number": 1,
            "record": {
                "variant_id": "rs1001",
                "position": 12345,
                "p_value": 0.05,
                "active": True,
                "note": None,
            },
        }
    ]

    result = process_native_records(records)

    stored = result["accepted_records"][0]["record"]

    assert stored["position"] == 12345
    assert isinstance(stored["position"], int)

    assert stored["p_value"] == 0.05
    assert isinstance(stored["p_value"], float)

    assert stored["active"] is True
    assert stored["note"] is None


def test_preserves_source_record_identity():
    records = [
        {
            "row_number": 17,
            "record": {
                "variant_id": "rs2001",
            },
        }
    ]

    result = process_native_records(records)

    assert (
        result["accepted_records"][0]["row_number"]
        == 17
    )


def test_preserves_all_rejection_reasons():
    def validator(record):
        return [
            "position must be integer",
            "p_value must be between 0 and 1",
        ]

    records = [
        {
            "row_number": 4,
            "record": {
                "variant_id": "rs3001",
                "position": "bad",
                "p_value": 2.5,
            },
        }
    ]

    result = process_native_records(
        records,
        validator=validator,
    )

    assert result["accepted_count"] == 0
    assert result["rejected_count"] == 1

    rejected = result["rejected_records"][0]

    assert rejected["row_number"] == 4

    assert rejected["errors"] == [
        "position must be integer",
        "p_value must be between 0 and 1",
    ]


def test_original_record_not_modified_for_validation():
    original = {
        "variant_id": "rs4001",
        "position": 999,
        "active": False,
        "note": None,
    }

    records = [
        {
            "row_number": 1,
            "record": original,
        }
    ]

    def validator(record):
        assert record["position"] == "999"
        assert record["active"] == "False"
        assert record["note"] == ""
        return []

    result = process_native_records(
        records,
        validator=validator,
    )

    stored = result["accepted_records"][0]["record"]

    assert stored["position"] == 999
    assert stored["active"] is False
    assert stored["note"] is None


def test_validation_view_is_string_compatible():
    view = build_validation_view(
        {
            "variant_id": "rs5001",
            "position": 123,
            "p_value": 0.01,
            "active": True,
            "note": None,
        }
    )

    assert view == {
        "variant_id": "rs5001",
        "position": "123",
        "p_value": "0.01",
        "active": "True",
        "note": "",
    }


def test_counts_accepted_and_rejected_records():
    def validator(record):
        if record["variant_id"] == "bad":
            return ["invalid variant"]
        return []

    records = [
        {
            "row_number": 1,
            "record": {
                "variant_id": "good",
            },
        },
        {
            "row_number": 2,
            "record": {
                "variant_id": "bad",
            },
        },
    ]

    result = process_native_records(
        records,
        validator=validator,
    )

    assert result["total_records"] == 2
    assert result["accepted_count"] == 1
    assert result["rejected_count"] == 1


def test_single_string_error_is_normalised():
    def validator(record):
        return "invalid record"

    result = process_native_records(
        [
            {
                "row_number": 3,
                "record": {
                    "variant_id": "rs6001",
                },
            }
        ],
        validator=validator,
    )

    assert result["rejected_records"][0]["errors"] == [
        "invalid record"
    ]
