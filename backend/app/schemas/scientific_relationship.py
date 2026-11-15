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


class ScientificAnnotationObservation(ScientificObservation):
    identities: dict[str, str | None]
    values: dict[str, str | int | float | bool | list[str] | None]
    resolution_method: Literal["source_ensembl", "unresolved"]
    resolution_note: str | None


class ScientificAnnotationPage(BaseModel):
    collection_id: UUID
    analysis_run_id: UUID
    target_kind: Literal["gene_annotations"]
    ensembl_id: str | None
    resolution_method: Literal["source_ensembl", "unresolved"] | None
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=200)
    offset: int = Field(ge=0)
    records: list[ScientificAnnotationObservation]

class ScientificNearestGenePage(BaseModel):
    collection_id: UUID
    analysis_run_id: UUID
    target_kind: Literal["nearest_genes"]
    ensembl_id: str | None
    variant_identifier: str | None
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=200)
    offset: int = Field(ge=0)
    records: list[ScientificObservation]


class ScientificWesObservation(ScientificObservation):
    identities: dict[str, str | None]
    values: dict[str, str | int | list[dict[str, str | int]] | None]
    gene_mapping_link_id: UUID | None
    resolution_method: Literal["gene_mapping", "unresolved"]
    resolution_note: str | None


class ScientificWesPage(BaseModel):
    collection_id: UUID
    analysis_run_id: UUID
    target_kind: Literal["wes"]
    ensembl_id: str | None
    gene_symbol: str | None
    resolution_method: Literal["gene_mapping", "unresolved"] | None
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=200)
    offset: int = Field(ge=0)
    records: list[ScientificWesObservation]

class ScientificBurdenObservation(ScientificObservation):
    values: dict[str, str | int | float | bool | list[str] | None]


class ScientificBurdenPage(BaseModel):
    collection_id: UUID
    analysis_run_id: UUID
    target_kind: Literal["burden_binning"]
    ensembl_id: str | None
    variant_identifier: str | None
    transcript_id: str | None
    burden_bin_id: str | None
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=200)
    offset: int = Field(ge=0)
    records: list[ScientificBurdenObservation]

class ScientificLdscCorrelationPage(BaseModel):
    collection_id: UUID
    analysis_run_id: UUID
    target_kind: Literal["ldsc_genetic_correlation"]
    phenotype: str | None
    other_phenotype: str | None
    ancestry: str | None
    project: str | None
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=200)
    offset: int = Field(ge=0)
    records: list[ScientificObservation]

class ScientificLdscHeritabilityPage(BaseModel):
    collection_id: UUID
    analysis_run_id: UUID
    target_kind: Literal["ldsc_partitioned_heritability"]
    phenotype: str | None
    annotation: str | None
    tissue: str | None
    biosample: str | None
    ancestry: str | None
    biosample_missing: bool | None
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=200)
    offset: int = Field(ge=0)
    records: list[ScientificObservation]


class ScientificMetaAnalysisPage(BaseModel):
    collection_id: UUID
    analysis_run_id: UUID
    target_kind: Literal["meta_analysis_specific", "meta_analysis_clumped"]
    variant_id: str | None
    phenotype: str | None
    ancestry: str | None
    meta_type_context: str | None
    lead_snp: bool | None
    clump_label: int | None
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=200)
    offset: int = Field(ge=0)
    records: list[ScientificObservation]


class ScientificHugeCommonObservation(ScientificObservation):
    identities: dict[str, str | None]


class ScientificHugeRareObservation(ScientificObservation):
    identities: dict[str, str | None]
    gene_mapping_link_id: UUID | None
    resolution_method: Literal["gene_mapping", "unresolved"]
    resolution_note: str | None


class ScientificHugeCommonPage(BaseModel):
    collection_id: UUID
    analysis_run_id: UUID
    target_kind: Literal["huge_common"]
    ensembl_id: str | None
    gene_symbol: str | None
    phenotype: str | None
    causal_variant_id: str | None
    resolution_method: None
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=200)
    offset: int = Field(ge=0)
    records: list[ScientificHugeCommonObservation]


class ScientificHugeRarePage(BaseModel):
    collection_id: UUID
    analysis_run_id: UUID
    target_kind: Literal["huge_rare"]
    ensembl_id: str | None
    gene_symbol: str | None
    phenotype: str | None
    causal_variant_id: None
    resolution_method: Literal["gene_mapping", "unresolved"] | None
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=200)
    offset: int = Field(ge=0)
    records: list[ScientificHugeRareObservation]
