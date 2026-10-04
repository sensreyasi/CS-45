"""Week 9 schema-configuration API contract models.

These models intentionally contain no SQLAlchemy dependency. They define the
stable API boundary that later persistence, validation, TSV processing and UI
work can implement.
"""

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

SchemaSourceFormat = Literal[
    "CSV",
    "TSV",
    "JSON",
    "NDJSON",
]
SchemaDataType = Literal[
    "string",
    "integer",
    "float",
    "boolean",
]


class SchemaRuleDeclaration(BaseModel):
    """Format-neutral validation-rule declaration."""

    name: str = Field(min_length=1)
    parameters: dict[str, object] = Field(
        default_factory=dict
    )

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(
                "rule name cannot be empty"
            )
        return cleaned


class SchemaTransformationDeclaration(BaseModel):
    """Format-neutral transformation declaration."""

    name: str = Field(min_length=1)
    parameters: dict[str, object] = Field(
        default_factory=dict
    )

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(
                "transformation name cannot be empty"
            )
        return cleaned


class SchemaFieldDefinition(BaseModel):
    """One source-to-target field mapping."""

    source_name: str = Field(min_length=1)
    target_name: str = Field(min_length=1)
    data_type: SchemaDataType
    required: bool = False
    nullable: bool = True

    @field_validator(
        "source_name",
        "target_name",
    )
    @classmethod
    def clean_field_name(
        cls,
        value: str,
    ) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(
                "field names cannot be empty"
            )
        return cleaned

    @model_validator(mode="after")
    def validate_required_nullable(self) -> Self:
        if self.required and self.nullable:
            raise ValueError(
                "a required field cannot be nullable"
            )
        return self


class SchemaConfigurationDefinition(BaseModel):
    """Reusable schema definition shared by create/version requests."""

    format: SchemaSourceFormat
    delimiter: str | None = None
    has_header: bool = True
    encoding: str = "utf-8"
    fields: list[SchemaFieldDefinition] = Field(
        min_length=1
    )
    validation_rules: list[
        SchemaRuleDeclaration
    ] = Field(default_factory=list)
    transformations: list[
        SchemaTransformationDeclaration
    ] = Field(default_factory=list)

    @field_validator("encoding")
    @classmethod
    def clean_encoding(
        cls,
        value: str,
    ) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(
                "encoding cannot be empty"
            )
        return cleaned

    @model_validator(mode="after")
    def validate_format_contract(self) -> Self:
        if self.format == "TSV":
            if self.delimiter != "\t":
                raise ValueError(
                    "TSV delimiter must be a single tab character"
                )
        elif self.format == "CSV":
            if (
                self.delimiter is not None
                and len(self.delimiter) != 1
            ):
                raise ValueError(
                    "CSV delimiter must be one character"
                )
        elif self.delimiter is not None:
            raise ValueError(
                "delimiter is only valid for CSV or TSV"
            )

        source_names = [
            field.source_name
            for field in self.fields
        ]
        target_names = [
            field.target_name
            for field in self.fields
        ]

        if len(source_names) != len(
            set(source_names)
        ):
            raise ValueError(
                "duplicate source field names are not allowed"
            )

        if len(target_names) != len(
            set(target_names)
        ):
            raise ValueError(
                "duplicate target field names are not allowed"
            )

        return self


class CreateSchemaConfigurationRequest(
    SchemaConfigurationDefinition
):
    """Create a named reusable schema configuration."""

    name: str = Field(min_length=1)
    description: str | None = None

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "clinical-sample-tsv",
                    "description": "TSV clinical sample schema",
                    "format": "TSV",
                    "delimiter": "\t",
                    "has_header": True,
                    "encoding": "utf-8",
                    "fields": [
                        {
                            "source_name": "sample_id",
                            "target_name": "sample_id",
                            "data_type": "string",
                            "required": True,
                            "nullable": False,
                        }
                    ],
                    "validation_rules": [],
                    "transformations": [],
                },
                {
                    "name": "clinical-sample-csv",
                    "description": "CSV clinical sample schema",
                    "format": "CSV",
                    "delimiter": ",",
                    "has_header": True,
                    "encoding": "utf-8",
                    "fields": [
                        {
                            "source_name": "sample_id",
                            "target_name": "sample_id",
                            "data_type": "string",
                            "required": True,
                            "nullable": False,
                        }
                    ],
                    "validation_rules": [],
                    "transformations": [],
                },
                {
                    "name": "clinical-sample-json",
                    "description": "JSON clinical sample schema",
                    "format": "JSON",
                    "has_header": False,
                    "encoding": "utf-8",
                    "fields": [
                        {
                            "source_name": "sample_id",
                            "target_name": "sample_id",
                            "data_type": "string",
                            "required": True,
                            "nullable": False,
                        }
                    ],
                    "validation_rules": [],
                    "transformations": [],
                },
                {
                    "name": "clinical-sample-ndjson",
                    "description": "NDJSON clinical sample schema",
                    "format": "NDJSON",
                    "has_header": False,
                    "encoding": "utf-8",
                    "fields": [
                        {
                            "source_name": "sample_id",
                            "target_name": "sample_id",
                            "data_type": "string",
                            "required": True,
                            "nullable": False,
                        }
                    ],
                    "validation_rules": [],
                    "transformations": [],
                },
            ]
        }
    )

    @field_validator("name")
    @classmethod
    def clean_name(
        cls,
        value: str,
    ) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(
                "configuration name cannot be empty"
            )
        return cleaned

    @field_validator("description")
    @classmethod
    def clean_description(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class CreateSchemaConfigurationVersionRequest(
    SchemaConfigurationDefinition
):
    """Create a new immutable version of an existing configuration."""

    description: str | None = None

    @field_validator("description")
    @classmethod
    def clean_description(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class SchemaConfigurationVersion(
    SchemaConfigurationDefinition
):
    """Immutable configuration snapshot resolved by ingestion workers."""

    id: UUID
    configuration_id: UUID
    version: int = Field(ge=1)
    is_active: bool
    created_by: str = Field(min_length=1)
    created_at: datetime

    model_config = ConfigDict(frozen=True)


class SchemaConfiguration(BaseModel):
    """Top-level reusable configuration resource."""

    id: UUID
    name: str
    description: str | None = None
    active_version_id: UUID | None = None
    is_active: bool
    created_by: str
    created_at: datetime


class SchemaConfigurationListResponse(BaseModel):
    """Accessible configuration collection."""

    configurations: list[
        SchemaConfiguration
    ] = Field(default_factory=list)


class ValidateSchemaSampleRequest(BaseModel):
    """Sample records supplied to contract-level validation."""

    records: list[
        dict[str, object]
    ] = Field(min_length=1)


class ValidateSchemaSampleResponse(BaseModel):
    """Result of testing a configuration against sample records."""

    valid: bool
    accepted_records: int = Field(ge=0)
    rejected_records: int = Field(ge=0)
    errors: list[str] = Field(
        default_factory=list
    )


class UploadSchemaSelectionRequest(BaseModel):
    """Backward-compatible upload selection for a schema version."""

    schema_configuration_version_id: UUID | None = None
