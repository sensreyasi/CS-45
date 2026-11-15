# FastAPI intentionally uses dependency calls in parameter defaults.
# ruff: noqa: B008

"""Authenticated scientific joins over explicitly linked observations."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.auth.authorization_contract import Principal
from app.auth.security import get_current_principal
from app.database.connection import get_db
from app.schemas.scientific_relationship import (
    ResultsKind,
    ScientificAnnotationPage,
    ScientificBurdenPage,
    ScientificGeneOverview,
    ScientificHugeCommonPage,
    ScientificHugeRarePage,
    ScientificLdscCorrelationPage,
    ScientificLdscHeritabilityPage,
    ScientificMetaAnalysisPage,
    ScientificNearestGenePage,
    ScientificObservationPage,
    ScientificWesPage,
)
from app.services.scientific_relationship_reader import (
    ScientificRelationshipReader,
)

router = APIRouter(
    prefix="/api/v1/scientific",
    tags=["scientific-relationships"],
)


def get_scientific_relationship_reader(
    session: Session = Depends(get_db),
):
    return ScientificRelationshipReader(session)


@router.get(
    "/collections/{collection_id}/analyses/{analysis_run_id}"
    "/genes/{ensembl_id}/observations",
    response_model=ScientificObservationPage,
    summary="Read one paginated family of linked gene observations",
)
def get_gene_observations(
    collection_id: UUID,
    analysis_run_id: UUID,
    ensembl_id: str = Path(min_length=1, max_length=255, pattern=r"^\S+$"),
    target_kind: ResultsKind = Query(default="cluster_variant_trait"),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
    reader: ScientificRelationshipReader = Depends(
        get_scientific_relationship_reader
    ),
):
    return reader.get_page(
        principal,
        collection_id=collection_id,
        analysis_run_id=analysis_run_id,
        ensembl_id=ensembl_id,
        target_kind=target_kind,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/collections/{collection_id}/analyses/{analysis_run_id}"
    "/genes/{ensembl_id}/overview",
    response_model=ScientificGeneOverview,
    summary="Read gene summaries, cluster traits and variant associations together",
)
def get_gene_overview(
    collection_id: UUID,
    analysis_run_id: UUID,
    ensembl_id: str = Path(min_length=1, max_length=255, pattern=r"^\S+$"),
    limit: int = Query(default=20, ge=1, le=200),
    gene_summary_offset: int = Query(default=0, ge=0),
    cluster_trait_offset: int = Query(default=0, ge=0),
    variant_offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
    reader: ScientificRelationshipReader = Depends(
        get_scientific_relationship_reader
    ),
):
    offsets = {
        "gene_summary": gene_summary_offset,
        "cluster_trait": cluster_trait_offset,
        "cluster_variant_trait": variant_offset,
    }
    sections = {
        kind: reader.get_page(
            principal,
            collection_id=collection_id,
            analysis_run_id=analysis_run_id,
            ensembl_id=ensembl_id,
            target_kind=kind,
            limit=limit,
            offset=offset,
        )
        for kind, offset in offsets.items()
    }
    return {
        "collection_id": collection_id,
        "analysis_run_id": analysis_run_id,
        "ensembl_id": ensembl_id,
        "sections": sections,
    }


@router.get(
    "/collections/{collection_id}/analyses/{analysis_run_id}/annotations",
    response_model=ScientificAnnotationPage,
    summary="Read gene annotation evidence and unresolved observations",
)
def get_gene_annotations(
    collection_id: UUID,
    analysis_run_id: UUID,
    ensembl_id: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r"^\S+$"
    ),
    resolution_method: Literal["source_ensembl", "unresolved"] | None = Query(
        default=None
    ),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
    reader: ScientificRelationshipReader = Depends(
        get_scientific_relationship_reader
    ),
):
    return reader.get_annotation_page(
        principal,
        collection_id=collection_id,
        analysis_run_id=analysis_run_id,
        ensembl_id=ensembl_id,
        resolution_method=resolution_method,
        limit=limit,
        offset=offset,
    )

@router.get(
    "/collections/{collection_id}/analyses/{analysis_run_id}/nearest-genes",
    response_model=ScientificNearestGenePage,
    summary="Read supplied nearest-gene associations",
)
def get_nearest_genes(
    collection_id: UUID,
    analysis_run_id: UUID,
    ensembl_id: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r"^\S+$"
    ),
    variant_identifier: str | None = Query(
        default=None, min_length=1, max_length=1024, pattern=r"^\S+$"
    ),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
    reader: ScientificRelationshipReader = Depends(
        get_scientific_relationship_reader
    ),
):
    return reader.get_nearest_gene_page(
        principal,
        collection_id=collection_id,
        analysis_run_id=analysis_run_id,
        ensembl_id=ensembl_id,
        variant_identifier=variant_identifier,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/collections/{collection_id}/analyses/{analysis_run_id}/wes",
    response_model=ScientificWesPage,
    summary="Read WES evidence with ordered masks and gene-resolution status",
)
def get_wes_observations(
    collection_id: UUID,
    analysis_run_id: UUID,
    ensembl_id: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r"^\S+$"
    ),
    gene_symbol: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r"^\S+$"
    ),
    resolution_method: Literal["gene_mapping", "unresolved"] | None = Query(
        default=None
    ),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
    reader: ScientificRelationshipReader = Depends(
        get_scientific_relationship_reader
    ),
):
    return reader.get_wes_page(
        principal,
        collection_id=collection_id,
        analysis_run_id=analysis_run_id,
        ensembl_id=ensembl_id,
        gene_symbol=gene_symbol,
        resolution_method=resolution_method,
        limit=limit,
        offset=offset,
    )

@router.get(
    "/collections/{collection_id}/analyses/{analysis_run_id}/burden-binning",
    response_model=ScientificBurdenPage,
    summary="Read burden-bin annotation evidence",
)
def get_burden_observations(
    collection_id: UUID,
    analysis_run_id: UUID,
    ensembl_id: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r"^\S+$"
    ),
    variant_identifier: str | None = Query(
        default=None, min_length=1, max_length=1024, pattern=r"^\S+$"
    ),
    transcript_id: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r"^\S+$"
    ),
    burden_bin_id: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r"^\S+$"
    ),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
    reader: ScientificRelationshipReader = Depends(
        get_scientific_relationship_reader
    ),
):
    return reader.get_burden_page(
        principal,
        collection_id=collection_id,
        analysis_run_id=analysis_run_id,
        ensembl_id=ensembl_id,
        variant_identifier=variant_identifier,
        transcript_id=transcript_id,
        burden_bin_id=burden_bin_id,
        limit=limit,
        offset=offset,
    )

@router.get(
    "/collections/{collection_id}/analyses/{analysis_run_id}/ldsc-correlations",
    response_model=ScientificLdscCorrelationPage,
    summary="Read LDSC phenotype-pair correlation evidence",
)
def get_ldsc_correlations(
    collection_id: UUID,
    analysis_run_id: UUID,
    phenotype: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r"^\S+$"
    ),
    other_phenotype: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r"^\S+$"
    ),
    ancestry: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r"^\S+$"
    ),
    project: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r"^\S+$"
    ),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
    reader: ScientificRelationshipReader = Depends(
        get_scientific_relationship_reader
    ),
):
    return reader.get_ldsc_correlation_page(
        principal,
        collection_id=collection_id,
        analysis_run_id=analysis_run_id,
        phenotype=phenotype,
        other_phenotype=other_phenotype,
        ancestry=ancestry,
        project=project,
        limit=limit,
        offset=offset,
    )

@router.get(
    "/collections/{collection_id}/analyses/{analysis_run_id}/ldsc-heritability",
    response_model=ScientificLdscHeritabilityPage,
    summary="Read LDSC partitioned-heritability evidence",
)
def get_ldsc_heritability(
    collection_id: UUID,
    analysis_run_id: UUID,
    phenotype: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r".*\S.*"
    ),
    annotation: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r".*\S.*"
    ),
    tissue: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r".*\S.*"
    ),
    biosample: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r".*\S.*"
    ),
    ancestry: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r".*\S.*"
    ),
    biosample_missing: bool | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
    reader: ScientificRelationshipReader = Depends(
        get_scientific_relationship_reader
    ),
):
    return reader.get_ldsc_heritability_page(
        principal,
        collection_id=collection_id,
        analysis_run_id=analysis_run_id,
        phenotype=phenotype,
        annotation=annotation,
        tissue=tissue,
        biosample=biosample,
        ancestry=ancestry,
        biosample_missing=biosample_missing,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/collections/{collection_id}/analyses/{analysis_run_id}"
    "/meta-analysis-specific",
    response_model=ScientificMetaAnalysisPage,
    summary="Read ancestry-specific meta-analysis evidence",
)
def get_meta_analysis_specific(
    collection_id: UUID,
    analysis_run_id: UUID,
    variant_id: str | None = Query(
        default=None, min_length=1, max_length=1024, pattern=r"^\S+$"
    ),
    phenotype: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r".*\S.*"
    ),
    ancestry: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r".*\S.*"
    ),
    meta_type_context: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r".*\S.*"
    ),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
    reader: ScientificRelationshipReader = Depends(
        get_scientific_relationship_reader
    ),
):
    return reader.get_meta_analysis_page(
        principal,
        collection_id=collection_id,
        analysis_run_id=analysis_run_id,
        target_kind="meta_analysis_specific",
        variant_id=variant_id,
        phenotype=phenotype,
        ancestry=ancestry,
        meta_type_context=meta_type_context,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/collections/{collection_id}/analyses/{analysis_run_id}"
    "/meta-analysis-clumped",
    response_model=ScientificMetaAnalysisPage,
    summary="Read ancestry-clumped meta-analysis evidence",
)
def get_meta_analysis_clumped(
    collection_id: UUID,
    analysis_run_id: UUID,
    variant_id: str | None = Query(
        default=None, min_length=1, max_length=1024, pattern=r"^\S+$"
    ),
    phenotype: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r".*\S.*"
    ),
    ancestry: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r".*\S.*"
    ),
    meta_type_context: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r".*\S.*"
    ),
    lead_snp: bool | None = Query(default=None),
    clump_label: int | None = Query(
        default=None, ge=-(2**63), le=2**63 - 1
    ),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
    reader: ScientificRelationshipReader = Depends(
        get_scientific_relationship_reader
    ),
):
    return reader.get_meta_analysis_page(
        principal,
        collection_id=collection_id,
        analysis_run_id=analysis_run_id,
        target_kind="meta_analysis_clumped",
        variant_id=variant_id,
        phenotype=phenotype,
        ancestry=ancestry,
        meta_type_context=meta_type_context,
        lead_snp=lead_snp,
        clump_label=clump_label,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/collections/{collection_id}/analyses/{analysis_run_id}"
    "/huge-common",
    response_model=ScientificHugeCommonPage,
    summary="Read HuGE common scientific evidence",
)
def get_huge_common(
    collection_id: UUID,
    analysis_run_id: UUID,
    ensembl_id: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r"^\S+$"
    ),
    gene_symbol: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r"^\S+$"
    ),
    phenotype: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r".*\S.*"
    ),
    causal_variant_id: str | None = Query(
        default=None, min_length=1, max_length=1024,
        pattern=r"^\S+$"
    ),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
    reader: ScientificRelationshipReader = Depends(
        get_scientific_relationship_reader
    ),
):
    return reader.get_huge_page(
        principal,
        collection_id=collection_id,
        analysis_run_id=analysis_run_id,
        target_kind="huge_common",
        ensembl_id=ensembl_id,
        gene_symbol=gene_symbol,
        phenotype=phenotype,
        causal_variant_id=causal_variant_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/collections/{collection_id}/analyses/{analysis_run_id}"
    "/huge-rare",
    response_model=ScientificHugeRarePage,
    summary="Read HuGE rare scientific evidence",
)
def get_huge_rare(
    collection_id: UUID,
    analysis_run_id: UUID,
    ensembl_id: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r"^\S+$"
    ),
    gene_symbol: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r"^\S+$"
    ),
    phenotype: str | None = Query(
        default=None, min_length=1, max_length=255, pattern=r".*\S.*"
    ),
    resolution_method: Literal["gene_mapping", "unresolved"] | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
    reader: ScientificRelationshipReader = Depends(
        get_scientific_relationship_reader
    ),
):
    return reader.get_huge_page(
        principal,
        collection_id=collection_id,
        analysis_run_id=analysis_run_id,
        target_kind="huge_rare",
        ensembl_id=ensembl_id,
        gene_symbol=gene_symbol,
        phenotype=phenotype,
        resolution_method=resolution_method,
        limit=limit,
        offset=offset,
    )
