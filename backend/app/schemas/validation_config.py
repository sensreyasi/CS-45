from typing import Literal

from pydantic import BaseModel, Field

SupportedType = Literal[
    "string",
    "integer",
    "float",
    "boolean",
]


class FieldValidationRule(BaseModel):
    """Validation rules for one configured field."""

    required: bool = False
    nullable: bool = False
    type: SupportedType = "string"

    minimum: float | int | None = None
    maximum: float | int | None = None


class TransformationConfig(BaseModel):
    """Transformations applied before record validation."""

    trim_whitespace: bool = False
    blank_to_null: bool = False

    rename_columns: dict[str, str] = Field(
        default_factory=dict
    )

    cast_types: bool = True


class ValidationConfig(BaseModel):
    """Reusable validation configuration for one dataset."""

    required_columns: list[str] = Field(
        default_factory=list
    )

    source_required_columns: list[str] = Field(
        default_factory=list
    )

    expected_columns: list[str] = Field(
        default_factory=list
    )

    reject_unexpected_columns: bool = False

    missing_required_reason_code: str = (
        "REQUIRED_FIELD"
    )

    rules: dict[str, FieldValidationRule] = Field(
        default_factory=dict
    )

    transformations: TransformationConfig = Field(
        default_factory=TransformationConfig
    )

    config_version: str = "validation-v1"


class ValidationErrorDetail(BaseModel):
    """Standard structured validation rejection reason."""

    field_path: str
    reason_code: str
    message: str
    value_preview: str | None = None


def default_scientific_validation_config() -> ValidationConfig:
    """Return the existing scientific rules as configuration."""

    return ValidationConfig(
        required_columns=[
            "variant_id",
            "chromosome",
            "position",
            "p_value",
        ],
        rules={
            "variant_id": FieldValidationRule(
                required=True,
                type="string",
            ),
            "chromosome": FieldValidationRule(
                required=True,
                type="string",
            ),
            "position": FieldValidationRule(
                required=True,
                type="integer",
                minimum=1,
            ),
            "p_value": FieldValidationRule(
                required=True,
                type="float",
                minimum=0,
                maximum=1,
            ),
        },
        transformations=TransformationConfig(
            trim_whitespace=True,
            blank_to_null=True,
            cast_types=True,
        ),
        config_version="validation-v1",
    )
