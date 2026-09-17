from app.schemas.validation_config import (
    default_scientific_validation_config,
)
from app.services.record_validator import (
    build_validator,
)


def test_build_validator_for_file_processor():
    config = default_scientific_validation_config()

    validator = build_validator(config)

    result = validator(
        {
            "variant_id": "rs1001",
            "chromosome": "1",
            "position": "12345",
            "p_value": "1.2",
        }
    )

    assert result["accepted"] is False

    assert result["record"]["position"] == 12345
    assert result["record"]["p_value"] == 1.2

    errors = result["errors"]

    assert len(errors) == 1
    assert errors[0]["field_path"] == "p_value"
    assert errors[0]["reason_code"] == "MAXIMUM_VALUE"

    assert (
        errors[0]["message"]
        == "Value must be less than or equal to 1"
    )
