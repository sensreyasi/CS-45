"""Response models for linked scientific Results."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

ResultsKind = Literal[
    "gene_summary", "cluster_trait", "cluster_variant_trait",
]


class ScientificObservation(BaseModel):
    source_record_id: int
    job_id: UUID
    source_record_number: int
    source_line: int | None
    schema_configuration_version_id: UUID
    target_profile_version_id: UUID
    identities: dict[str, str]
    values: dict[str, str | int | float | bool | None]


class ScientificObservationPage(BaseModel):
    collection_id: UUID
    analysis_run_id: UUID
    ensembl_id: str
    target_kind: ResultsKind
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=200)
    offset: int = Field(ge=0)
    records: list[ScientificObservation]


class ScientificGeneOverview(BaseModel):
    collection_id: UUID
    analysis_run_id: UUID
    ensembl_id: str
    sections: dict[ResultsKind, ScientificObservationPage]
