"""Week 10 target-profile API contract models.

These models define the stable production API boundary for target-profile
selection and typed-record retrieval. Persistence and typed batch-writing are
owned by the Week 10 database and ingestion integration stories.
"""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

TargetDataType = Literal[
    "string",
    "integer",
    "big_integer",
    "decimal",
    "float",
    "boolean",
    "date",
    "timestamp",
]

TypedTargetValue = (
    str
    | int
    | float
    | bool
    | date
    | datetime
    | None
)


class TargetFieldDefinition(BaseModel):
    """One approved field in a fixed target-profile version."""

    name: str = Field(min_length=1)
    description: str | None = None
    data_type: TargetDataType
    required: bool = False
    nullable: bool = True

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(
                "target field name cannot be empty"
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

    @model_validator(mode="after")
    def validate_required_nullable(
        self,
    ) -> "TargetFieldDefinition":
        if self.required and self.nullable:
            raise ValueError(
                "a required target field cannot be nullable"
            )
        return self


class SourceToTargetMapping(BaseModel):
    """Approved source-to-target mapping for one profile version."""

    source_field: str = Field(min_length=1)
    target_field: str = Field(min_length=1)
    transformations: list[str] = Field(
        default_factory=list
    )

    @field_validator(
        "source_field",
        "target_field",
    )
    @classmethod
    def clean_field_name(
        cls,
        value: str,
    ) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(
                "mapping field names cannot be empty"
            )
        return cleaned

    @field_validator("transformations")
    @classmethod
    def clean_transformations(
        cls,
        value: list[str],
    ) -> list[str]:
        cleaned = [
            item.strip()
            for item in value
            if item.strip()
        ]
        if len(cleaned) != len(value):
            raise ValueError(
                "transformation names cannot be empty"
            )
        return cleaned


class TargetProfileVersion(BaseModel):
    """Immutable approved destination structure."""

    id: UUID
    profile_id: UUID
    version: int = Field(ge=1)
    fields: list[TargetFieldDefinition] = Field(
        min_length=1
    )
    mappings: list[SourceToTargetMapping] = Field(
        default_factory=list
    )
    is_active: bool
    created_by: str = Field(min_length=1)
    created_at: datetime

    model_config = ConfigDict(frozen=True)

    @model_validator(mode="after")
    def validate_mapping_targets(
        self,
    ) -> "TargetProfileVersion":
        field_names = {
            field.name
            for field in self.fields
        }
        mapping_sources = [
            mapping.source_field
            for mapping in self.mappings
        ]
        mapping_targets = [
            mapping.target_field
            for mapping in self.mappings
        ]

        if len(mapping_sources) != len(
            set(mapping_sources)
        ):
            raise ValueError(
                "duplicate source mappings are not allowed"
            )

        unknown_targets = (
            set(mapping_targets) - field_names
        )
        if unknown_targets:
            raise ValueError(
                "mappings may only reference approved target fields"
            )

        return self


class TargetProfile(BaseModel):
    """Top-level target-profile resource."""

    id: UUID
    name: str = Field(min_length=1)
    description: str | None = None
    active_version_id: UUID | None = None
    is_active: bool
    created_by: str = Field(min_length=1)
    created_at: datetime

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError(
                "target profile name cannot be empty"
            )
        return cleaned


class TargetProfileListResponse(BaseModel):
    """Accessible target-profile collection."""

    profiles: list[TargetProfile] = Field(
        default_factory=list
    )


class TargetProfileVersionListResponse(BaseModel):
    """Immutable versions for one accessible target profile."""

    versions: list[TargetProfileVersion] = Field(
        default_factory=list
    )


class UploadTargetProfileSelectionRequest(BaseModel):
    """Optional target-profile selection added to the upload contract."""

    target_profile_version_id: UUID | None = None


class TypedTargetRecord(BaseModel):
    """Stable typed-record API envelope for accepted target data."""

    job_id: UUID
    source_record_number: int = Field(ge=1)
    source_line: int | None = Field(
        default=None,
        ge=1,
    )
    schema_configuration_version_id: UUID
    target_profile_version_id: UUID
    values: dict[str, TypedTargetValue]
    created_at: datetime


class TargetRecordListResponse(BaseModel):
    """Typed target records visible for one ingestion job."""

    job_id: UUID
    records: list[TypedTargetRecord] = Field(
        default_factory=list
    )
