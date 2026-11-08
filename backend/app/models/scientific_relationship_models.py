"""Scientific identities and analysis context, scoped by collection.

Collection membership does not itself grant access to source datasets.
Existing typed tables remain the authoritative scientific observations.
"""

from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID

from app.database.connection import Base


class ScientificIdentityMixin:
    id = Column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4()),
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class ScientificCollection(ScientificIdentityMixin, Base):
    """Explicit grouping of related scientific data."""

    __tablename__ = "scientific_collections"

    name = Column(Text, nullable=False)
    owner_sub = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "owner_sub",
            "name",
            name="uq_scientific_collection_owner_name",
        ),
    )


class ScientificAnalysisRun(ScientificIdentityMixin, Base):
    """One explicitly identified analysis within a collection."""

    __tablename__ = "scientific_analysis_runs"

    collection_id = Column(
        UUID(as_uuid=False),
        ForeignKey("scientific_collections.id", ondelete="RESTRICT"),
        nullable=False,
    )
    run_key = Column(Text, nullable=False)
    description = Column(Text, nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "collection_id",
            "run_key",
            name="uq_scientific_run_key",
        ),
        UniqueConstraint(
            "collection_id",
            "id",
            name="uq_scientific_run_scope",
        ),
    )


class ScientificRunJob(Base):
    """Explicitly associate an ingestion job with an analysis run."""

    __tablename__ = "scientific_run_jobs"

    collection_id = Column(UUID(as_uuid=False), primary_key=True)
    analysis_run_id = Column(UUID(as_uuid=False), primary_key=True)
    job_id = Column(
        UUID(as_uuid=False),
        ForeignKey("ingestion_jobs.job_id", ondelete="RESTRICT"),
        primary_key=True,
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id"],
            ["scientific_analysis_runs.collection_id", "scientific_analysis_runs.id"],
            ondelete="RESTRICT",
            name="fk_scientific_run_job_scope",
        ),
    )


class ScientificGene(ScientificIdentityMixin, Base):
    """Namespaced gene identity; symbols are separate identifiers."""

    __tablename__ = "scientific_genes"

    collection_id = Column(
        UUID(as_uuid=False),
        ForeignKey("scientific_collections.id", ondelete="RESTRICT"),
        nullable=False,
    )
    namespace = Column(Text, nullable=False)
    accession = Column(Text, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "collection_id",
            "namespace",
            "accession",
            name="uq_scientific_gene_identity",
        ),
        UniqueConstraint(
            "collection_id",
            "id",
            name="uq_scientific_gene_scope",
        ),
    )


class ScientificGeneIdentifier(ScientificIdentityMixin, Base):
    """Preserve aliases without assuming symbols uniquely identify genes."""

    __tablename__ = "scientific_gene_identifiers"

    collection_id = Column(UUID(as_uuid=False), nullable=False)
    gene_id = Column(UUID(as_uuid=False), nullable=False)
    namespace = Column(Text, nullable=False)
    identifier = Column(Text, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "gene_id"],
            ["scientific_genes.collection_id", "scientific_genes.id"],
            ondelete="RESTRICT",
            name="fk_scientific_gene_identifier_scope",
        ),
        UniqueConstraint(
            "collection_id",
            "gene_id",
            "namespace",
            "identifier",
            name="uq_scientific_gene_identifier",
        ),
    )


class ScientificVariant(ScientificIdentityMixin, Base):
    """Source-qualified identity; rsIDs and allele IDs are not auto-merged."""

    __tablename__ = "scientific_variants"

    collection_id = Column(
        UUID(as_uuid=False),
        ForeignKey("scientific_collections.id", ondelete="RESTRICT"),
        nullable=False,
    )
    namespace = Column(Text, nullable=False)
    identifier = Column(Text, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "collection_id",
            "namespace",
            "identifier",
            name="uq_scientific_variant_identity",
        ),
        UniqueConstraint(
            "collection_id",
            "id",
            name="uq_scientific_variant_scope",
        ),
    )


class ScientificPhenotype(ScientificIdentityMixin, Base):
    """Namespaced phenotype identity with its display label."""

    __tablename__ = "scientific_phenotypes"

    collection_id = Column(
        UUID(as_uuid=False),
        ForeignKey("scientific_collections.id", ondelete="RESTRICT"),
        nullable=False,
    )
    namespace = Column(Text, nullable=False)
    identifier = Column(Text, nullable=False)
    display_name = Column(Text, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "collection_id",
            "namespace",
            "identifier",
            name="uq_scientific_phenotype_identity",
        ),
        UniqueConstraint(
            "collection_id",
            "id",
            name="uq_scientific_phenotype_scope",
        ),
    )


class ScientificCluster(ScientificIdentityMixin, Base):
    """A cluster belongs to one gene and one analysis run."""

    __tablename__ = "scientific_clusters"

    collection_id = Column(UUID(as_uuid=False), nullable=False)
    analysis_run_id = Column(UUID(as_uuid=False), nullable=False)
    gene_id = Column(UUID(as_uuid=False), nullable=False)
    source_label = Column(Text, nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id"],
            ["scientific_analysis_runs.collection_id", "scientific_analysis_runs.id"],
            ondelete="RESTRICT",
            name="fk_scientific_cluster_run_scope",
        ),
        ForeignKeyConstraint(
            ["collection_id", "gene_id"],
            ["scientific_genes.collection_id", "scientific_genes.id"],
            ondelete="RESTRICT",
            name="fk_scientific_cluster_gene_scope",
        ),
        UniqueConstraint(
            "collection_id",
            "analysis_run_id",
            "gene_id",
            "source_label",
            name="uq_scientific_cluster_identity",
        ),
        UniqueConstraint(
            "collection_id",
            "id",
            name="uq_scientific_cluster_scope",
        ),
        UniqueConstraint(
            "collection_id",
            "analysis_run_id",
            "id",
            name="uq_scientific_cluster_run_identity",
        ),
    )


class ScientificGeneMappingLink(ScientificIdentityMixin, Base):
    """Scientific links backed by an actual typed source row."""

    __tablename__ = "scientific_gene_mapping_links"

    collection_id = Column(UUID(as_uuid=False), nullable=False)
    analysis_run_id = Column(UUID(as_uuid=False), nullable=False)
    source_record_id = Column(
        BigInteger,
        ForeignKey("target_gene_identifier_mapping.id", ondelete="RESTRICT"),
        nullable=False,
    )
    gene_id = Column(UUID(as_uuid=False), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id"],
            ["scientific_analysis_runs.collection_id", "scientific_analysis_runs.id"],
            ondelete="RESTRICT",
            name="fk_sci_gene_mapping_run",
        ),
        UniqueConstraint(
            "collection_id",
            "analysis_run_id",
            "source_record_id",
            name="uq_sci_gene_mapping_source",
        ),
        Index(
            "ix_sci_gene_mapping_source",
            "source_record_id",
        ),
        ForeignKeyConstraint(
            ["collection_id", "gene_id"],
            ["scientific_genes.collection_id", "scientific_genes.id"],
            ondelete="RESTRICT",
            name="fk_sci_gene_mapping_gene",
        ),
        Index(
            "ix_sci_gene_mapping_gene",
            "collection_id",
            "analysis_run_id",
            "gene_id",
        ),
    )


class ScientificGeneSummaryLink(ScientificIdentityMixin, Base):
    """Scientific links backed by an actual typed source row."""

    __tablename__ = "scientific_gene_summary_links"

    collection_id = Column(UUID(as_uuid=False), nullable=False)
    analysis_run_id = Column(UUID(as_uuid=False), nullable=False)
    source_record_id = Column(
        BigInteger,
        ForeignKey("target_gene_summary.id", ondelete="RESTRICT"),
        nullable=False,
    )
    cluster_id = Column(UUID(as_uuid=False), nullable=False)
    phenotype_id = Column(UUID(as_uuid=False), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id"],
            ["scientific_analysis_runs.collection_id", "scientific_analysis_runs.id"],
            ondelete="RESTRICT",
            name="fk_sci_gene_summary_run",
        ),
        UniqueConstraint(
            "collection_id",
            "analysis_run_id",
            "source_record_id",
            name="uq_sci_gene_summary_source",
        ),
        Index(
            "ix_sci_gene_summary_source",
            "source_record_id",
        ),
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id", "cluster_id"],
            [
                "scientific_clusters.collection_id",
                "scientific_clusters.analysis_run_id",
                "scientific_clusters.id",
            ],
            ondelete="RESTRICT",
            name="fk_sci_gene_summary_cluster",
        ),
        Index(
            "ix_sci_gene_summary_cluster",
            "collection_id",
            "analysis_run_id",
            "cluster_id",
        ),
        ForeignKeyConstraint(
            ["collection_id", "phenotype_id"],
            ["scientific_phenotypes.collection_id", "scientific_phenotypes.id"],
            ondelete="RESTRICT",
            name="fk_sci_gene_summary_phenotype",
        ),
        Index(
            "ix_sci_gene_summary_phenotype",
            "collection_id",
            "analysis_run_id",
            "phenotype_id",
        ),
    )


class ScientificClusterTraitLink(ScientificIdentityMixin, Base):
    """Scientific links backed by an actual typed source row."""

    __tablename__ = "scientific_cluster_trait_links"

    collection_id = Column(UUID(as_uuid=False), nullable=False)
    analysis_run_id = Column(UUID(as_uuid=False), nullable=False)
    source_record_id = Column(
        BigInteger,
        ForeignKey("target_cluster_trait.id", ondelete="RESTRICT"),
        nullable=False,
    )
    cluster_id = Column(UUID(as_uuid=False), nullable=False)
    phenotype_id = Column(UUID(as_uuid=False), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id"],
            ["scientific_analysis_runs.collection_id", "scientific_analysis_runs.id"],
            ondelete="RESTRICT",
            name="fk_sci_cluster_trait_run",
        ),
        UniqueConstraint(
            "collection_id",
            "analysis_run_id",
            "source_record_id",
            name="uq_sci_cluster_trait_source",
        ),
        Index(
            "ix_sci_cluster_trait_source",
            "source_record_id",
        ),
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id", "cluster_id"],
            [
                "scientific_clusters.collection_id",
                "scientific_clusters.analysis_run_id",
                "scientific_clusters.id",
            ],
            ondelete="RESTRICT",
            name="fk_sci_cluster_trait_cluster",
        ),
        Index(
            "ix_sci_cluster_trait_cluster",
            "collection_id",
            "analysis_run_id",
            "cluster_id",
        ),
        ForeignKeyConstraint(
            ["collection_id", "phenotype_id"],
            ["scientific_phenotypes.collection_id", "scientific_phenotypes.id"],
            ondelete="RESTRICT",
            name="fk_sci_cluster_trait_phenotype",
        ),
        Index(
            "ix_sci_cluster_trait_phenotype",
            "collection_id",
            "analysis_run_id",
            "phenotype_id",
        ),
    )


class ScientificRawResultLink(ScientificIdentityMixin, Base):
    """Scientific links backed by an actual typed source row."""

    __tablename__ = "scientific_raw_result_links"

    collection_id = Column(UUID(as_uuid=False), nullable=False)
    analysis_run_id = Column(UUID(as_uuid=False), nullable=False)
    source_record_id = Column(
        BigInteger,
        ForeignKey("target_cluster_variant_trait.id", ondelete="RESTRICT"),
        nullable=False,
    )
    cluster_id = Column(UUID(as_uuid=False), nullable=False)
    variant_id = Column(UUID(as_uuid=False), nullable=False)
    phenotype_id = Column(UUID(as_uuid=False), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id"],
            ["scientific_analysis_runs.collection_id", "scientific_analysis_runs.id"],
            ondelete="RESTRICT",
            name="fk_sci_raw_result_run",
        ),
        UniqueConstraint(
            "collection_id",
            "analysis_run_id",
            "source_record_id",
            name="uq_sci_raw_result_source",
        ),
        Index(
            "ix_sci_raw_result_source",
            "source_record_id",
        ),
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id", "cluster_id"],
            [
                "scientific_clusters.collection_id",
                "scientific_clusters.analysis_run_id",
                "scientific_clusters.id",
            ],
            ondelete="RESTRICT",
            name="fk_sci_raw_result_cluster",
        ),
        Index(
            "ix_sci_raw_result_cluster",
            "collection_id",
            "analysis_run_id",
            "cluster_id",
        ),
        ForeignKeyConstraint(
            ["collection_id", "variant_id"],
            ["scientific_variants.collection_id", "scientific_variants.id"],
            ondelete="RESTRICT",
            name="fk_sci_raw_result_variant",
        ),
        Index(
            "ix_sci_raw_result_variant",
            "collection_id",
            "analysis_run_id",
            "variant_id",
        ),
        ForeignKeyConstraint(
            ["collection_id", "phenotype_id"],
            ["scientific_phenotypes.collection_id", "scientific_phenotypes.id"],
            ondelete="RESTRICT",
            name="fk_sci_raw_result_phenotype",
        ),
        Index(
            "ix_sci_raw_result_phenotype",
            "collection_id",
            "analysis_run_id",
            "phenotype_id",
        ),
    )


class ScientificHugeCommonLink(ScientificIdentityMixin, Base):
    """Scientific links backed by an actual typed source row."""

    __tablename__ = "scientific_huge_common_links"

    collection_id = Column(UUID(as_uuid=False), nullable=False)
    analysis_run_id = Column(UUID(as_uuid=False), nullable=False)
    source_record_id = Column(
        BigInteger,
        ForeignKey("target_huge_common.id", ondelete="RESTRICT"),
        nullable=False,
    )
    gene_id = Column(UUID(as_uuid=False), nullable=False)
    phenotype_id = Column(UUID(as_uuid=False), nullable=False)
    variant_id = Column(UUID(as_uuid=False), nullable=True)

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id"],
            ["scientific_analysis_runs.collection_id", "scientific_analysis_runs.id"],
            ondelete="RESTRICT",
            name="fk_sci_huge_common_run",
        ),
        UniqueConstraint(
            "collection_id",
            "analysis_run_id",
            "source_record_id",
            name="uq_sci_huge_common_source",
        ),
        Index(
            "ix_sci_huge_common_source",
            "source_record_id",
        ),
        ForeignKeyConstraint(
            ["collection_id", "gene_id"],
            ["scientific_genes.collection_id", "scientific_genes.id"],
            ondelete="RESTRICT",
            name="fk_sci_huge_common_gene",
        ),
        Index(
            "ix_sci_huge_common_gene",
            "collection_id",
            "analysis_run_id",
            "gene_id",
        ),
        ForeignKeyConstraint(
            ["collection_id", "phenotype_id"],
            ["scientific_phenotypes.collection_id", "scientific_phenotypes.id"],
            ondelete="RESTRICT",
            name="fk_sci_huge_common_phenotype",
        ),
        Index(
            "ix_sci_huge_common_phenotype",
            "collection_id",
            "analysis_run_id",
            "phenotype_id",
        ),
        ForeignKeyConstraint(
            ["collection_id", "variant_id"],
            ["scientific_variants.collection_id", "scientific_variants.id"],
            ondelete="RESTRICT",
            name="fk_sci_huge_common_variant",
        ),
        Index(
            "ix_sci_huge_common_variant",
            "collection_id",
            "analysis_run_id",
            "variant_id",
        ),
    )


class ScientificHugeRareLink(ScientificIdentityMixin, Base):
    """Scientific links backed by an actual typed source row."""

    __tablename__ = "scientific_huge_rare_links"

    collection_id = Column(UUID(as_uuid=False), nullable=False)
    analysis_run_id = Column(UUID(as_uuid=False), nullable=False)
    source_record_id = Column(
        BigInteger,
        ForeignKey("target_huge_rare.id", ondelete="RESTRICT"),
        nullable=False,
    )
    gene_id = Column(UUID(as_uuid=False), nullable=True)
    phenotype_id = Column(UUID(as_uuid=False), nullable=False)

    gene_mapping_link_id = Column(
        UUID(as_uuid=False),
        ForeignKey("scientific_gene_mapping_links.id", ondelete="RESTRICT"),
        nullable=True,
    )
    resolution_method = Column(Text, nullable=False)
    resolution_note = Column(Text, nullable=True)

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id"],
            ["scientific_analysis_runs.collection_id", "scientific_analysis_runs.id"],
            ondelete="RESTRICT",
            name="fk_sci_huge_rare_run",
        ),
        UniqueConstraint(
            "collection_id",
            "analysis_run_id",
            "source_record_id",
            name="uq_sci_huge_rare_source",
        ),
        Index(
            "ix_sci_huge_rare_source",
            "source_record_id",
        ),
        ForeignKeyConstraint(
            ["collection_id", "gene_id"],
            ["scientific_genes.collection_id", "scientific_genes.id"],
            ondelete="RESTRICT",
            name="fk_sci_huge_rare_gene",
        ),
        Index(
            "ix_sci_huge_rare_gene",
            "collection_id",
            "analysis_run_id",
            "gene_id",
        ),
        ForeignKeyConstraint(
            ["collection_id", "phenotype_id"],
            ["scientific_phenotypes.collection_id", "scientific_phenotypes.id"],
            ondelete="RESTRICT",
            name="fk_sci_huge_rare_phenotype",
        ),
        Index(
            "ix_sci_huge_rare_phenotype",
            "collection_id",
            "analysis_run_id",
            "phenotype_id",
        ),
        CheckConstraint(
            "(resolution_method = 'gene_mapping' "
            "AND gene_id IS NOT NULL AND gene_mapping_link_id IS NOT NULL) "
            "OR (resolution_method = 'unresolved' "
            "AND gene_id IS NULL AND gene_mapping_link_id IS NULL)",
            name="ck_sci_huge_rare_resolution",
        ),
        Index(
            "ix_sci_huge_rare_mapping",
            "gene_mapping_link_id",
        ),
    )


class ScientificGwasLink(ScientificIdentityMixin, Base):
    """Scientific links backed by an actual typed source row."""

    __tablename__ = "scientific_gwas_links"

    collection_id = Column(UUID(as_uuid=False), nullable=False)
    analysis_run_id = Column(UUID(as_uuid=False), nullable=False)
    source_record_id = Column(
        BigInteger,
        ForeignKey("target_gwas_summary.id", ondelete="RESTRICT"),
        nullable=False,
    )
    variant_id = Column(UUID(as_uuid=False), nullable=False)
    phenotype_id = Column(UUID(as_uuid=False), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id"],
            ["scientific_analysis_runs.collection_id", "scientific_analysis_runs.id"],
            ondelete="RESTRICT",
            name="fk_sci_gwas_run",
        ),
        UniqueConstraint(
            "collection_id",
            "analysis_run_id",
            "source_record_id",
            name="uq_sci_gwas_source",
        ),
        Index(
            "ix_sci_gwas_source",
            "source_record_id",
        ),
        ForeignKeyConstraint(
            ["collection_id", "variant_id"],
            ["scientific_variants.collection_id", "scientific_variants.id"],
            ondelete="RESTRICT",
            name="fk_sci_gwas_variant",
        ),
        Index(
            "ix_sci_gwas_variant",
            "collection_id",
            "analysis_run_id",
            "variant_id",
        ),
        ForeignKeyConstraint(
            ["collection_id", "phenotype_id"],
            ["scientific_phenotypes.collection_id", "scientific_phenotypes.id"],
            ondelete="RESTRICT",
            name="fk_sci_gwas_phenotype",
        ),
        Index(
            "ix_sci_gwas_phenotype",
            "collection_id",
            "analysis_run_id",
            "phenotype_id",
        ),
    )


class ScientificGeneAnnotationLink(ScientificIdentityMixin, Base):
    """Retain annotation evidence even when gene identity is unresolved."""

    __tablename__ = "scientific_gene_annotation_links"

    collection_id = Column(UUID(as_uuid=False), nullable=False)
    analysis_run_id = Column(UUID(as_uuid=False), nullable=False)
    source_record_id = Column(
        BigInteger,
        ForeignKey("target_gene_annotations.id", ondelete="RESTRICT"),
        nullable=False,
    )
    gene_id = Column(UUID(as_uuid=False), nullable=True)
    resolution_method = Column(Text, nullable=False)
    resolution_note = Column(Text, nullable=True)

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id"],
            ["scientific_analysis_runs.collection_id", "scientific_analysis_runs.id"],
            ondelete="RESTRICT",
            name="fk_sci_gene_annotation_run",
        ),
        ForeignKeyConstraint(
            ["collection_id", "gene_id"],
            ["scientific_genes.collection_id", "scientific_genes.id"],
            ondelete="RESTRICT",
            name="fk_sci_gene_annotation_gene",
        ),
        UniqueConstraint(
            "collection_id",
            "analysis_run_id",
            "source_record_id",
            name="uq_sci_gene_annotation_source",
        ),
        CheckConstraint(
            "(resolution_method = 'source_ensembl' AND gene_id IS NOT NULL) "
            "OR (resolution_method = 'unresolved' AND gene_id IS NULL)",
            name="ck_sci_gene_annotation_resolution",
        ),
        Index("ix_sci_gene_annotation_source", "source_record_id"),
        Index(
            "ix_sci_gene_annotation_gene",
            "collection_id",
            "analysis_run_id",
            "gene_id",
        ),
    )


class ScientificNearestGeneLink(ScientificIdentityMixin, Base):
    """A supplied nearest-gene association backed by a typed observation."""

    __tablename__ = "scientific_nearest_gene_links"

    collection_id = Column(UUID(as_uuid=False), nullable=False)
    analysis_run_id = Column(UUID(as_uuid=False), nullable=False)
    source_record_id = Column(
        BigInteger,
        ForeignKey("target_nearest_genes.id", ondelete="RESTRICT"),
        nullable=False,
    )
    variant_id = Column(UUID(as_uuid=False), nullable=False)
    gene_id = Column(UUID(as_uuid=False), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id"],
            ["scientific_analysis_runs.collection_id", "scientific_analysis_runs.id"],
            ondelete="RESTRICT",
            name="fk_sci_nearest_gene_run",
        ),
        ForeignKeyConstraint(
            ["collection_id", "variant_id"],
            ["scientific_variants.collection_id", "scientific_variants.id"],
            ondelete="RESTRICT",
            name="fk_sci_nearest_gene_variant",
        ),
        ForeignKeyConstraint(
            ["collection_id", "gene_id"],
            ["scientific_genes.collection_id", "scientific_genes.id"],
            ondelete="RESTRICT",
            name="fk_sci_nearest_gene_gene",
        ),
        UniqueConstraint(
            "collection_id",
            "analysis_run_id",
            "source_record_id",
            name="uq_sci_nearest_gene_source",
        ),
        Index("ix_sci_nearest_gene_source", "source_record_id"),
        Index(
            "ix_sci_nearest_gene_variant",
            "collection_id",
            "analysis_run_id",
            "variant_id",
        ),
        Index(
            "ix_sci_nearest_gene_gene",
            "collection_id",
            "analysis_run_id",
            "gene_id",
        ),
    )


class ScientificWesLink(ScientificIdentityMixin, Base):
    """WES evidence with explicit gene-resolution status."""

    __tablename__ = "scientific_wes_links"

    collection_id = Column(UUID(as_uuid=False), nullable=False)
    analysis_run_id = Column(UUID(as_uuid=False), nullable=False)
    source_record_id = Column(
        BigInteger,
        ForeignKey("target_wes_genes.id", ondelete="RESTRICT"),
        nullable=False,
    )
    gene_id = Column(UUID(as_uuid=False), nullable=True)
    phenotype_id = Column(UUID(as_uuid=False), nullable=False)
    gene_mapping_link_id = Column(
        UUID(as_uuid=False),
        ForeignKey("scientific_gene_mapping_links.id", ondelete="RESTRICT"),
        nullable=True,
    )
    resolution_method = Column(Text, nullable=False)
    resolution_note = Column(Text, nullable=True)

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id"],
            ["scientific_analysis_runs.collection_id", "scientific_analysis_runs.id"],
            ondelete="RESTRICT",
            name="fk_sci_wes_run",
        ),
        ForeignKeyConstraint(
            ["collection_id", "gene_id"],
            ["scientific_genes.collection_id", "scientific_genes.id"],
            ondelete="RESTRICT",
            name="fk_sci_wes_gene",
        ),
        ForeignKeyConstraint(
            ["collection_id", "phenotype_id"],
            ["scientific_phenotypes.collection_id", "scientific_phenotypes.id"],
            ondelete="RESTRICT",
            name="fk_sci_wes_phenotype",
        ),
        UniqueConstraint(
            "collection_id",
            "analysis_run_id",
            "source_record_id",
            name="uq_sci_wes_source",
        ),
        CheckConstraint(
            "(resolution_method = 'gene_mapping' "
            "AND gene_id IS NOT NULL AND gene_mapping_link_id IS NOT NULL) "
            "OR (resolution_method = 'unresolved' "
            "AND gene_id IS NULL AND gene_mapping_link_id IS NULL)",
            name="ck_sci_wes_resolution",
        ),
        Index("ix_sci_wes_source", "source_record_id"),
        Index(
            "ix_sci_wes_gene",
            "collection_id",
            "analysis_run_id",
            "gene_id",
        ),
        Index(
            "ix_sci_wes_phenotype",
            "collection_id",
            "analysis_run_id",
            "phenotype_id",
        ),
        Index("ix_sci_wes_mapping", "gene_mapping_link_id"),
    )


class ScientificBurdenBinningLink(ScientificIdentityMixin, Base):
    """Gene-variant evidence backed by a supplied burden annotation."""

    __tablename__ = "scientific_burden_binning_links"

    collection_id = Column(UUID(as_uuid=False), nullable=False)
    analysis_run_id = Column(UUID(as_uuid=False), nullable=False)
    source_record_id = Column(
        BigInteger,
        ForeignKey("target_burden_binning.id", ondelete="RESTRICT"),
        nullable=False,
    )
    gene_id = Column(UUID(as_uuid=False), nullable=False)
    variant_id = Column(UUID(as_uuid=False), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id"],
            ["scientific_analysis_runs.collection_id", "scientific_analysis_runs.id"],
            ondelete="RESTRICT",
            name="fk_sci_burden_run",
        ),
        ForeignKeyConstraint(
            ["collection_id", "gene_id"],
            ["scientific_genes.collection_id", "scientific_genes.id"],
            ondelete="RESTRICT",
            name="fk_sci_burden_gene",
        ),
        ForeignKeyConstraint(
            ["collection_id", "variant_id"],
            ["scientific_variants.collection_id", "scientific_variants.id"],
            ondelete="RESTRICT",
            name="fk_sci_burden_variant",
        ),
        UniqueConstraint(
            "collection_id",
            "analysis_run_id",
            "source_record_id",
            name="uq_sci_burden_source",
        ),
        Index("ix_sci_burden_source", "source_record_id"),
        Index(
            "ix_sci_burden_gene",
            "collection_id",
            "analysis_run_id",
            "gene_id",
        ),
        Index(
            "ix_sci_burden_variant",
            "collection_id",
            "analysis_run_id",
            "variant_id",
        ),
    )


class ScientificLdscCorrelationLink(ScientificIdentityMixin, Base):
    """Ordered phenotype-pair evidence from a supplied LDSC observation."""

    __tablename__ = "scientific_ldsc_correlation_links"

    collection_id = Column(UUID(as_uuid=False), nullable=False)
    analysis_run_id = Column(UUID(as_uuid=False), nullable=False)
    source_record_id = Column(
        BigInteger,
        ForeignKey("target_ldsc_genetic_correlation.id", ondelete="RESTRICT"),
        nullable=False,
    )
    phenotype_id = Column(UUID(as_uuid=False), nullable=False)
    other_phenotype_id = Column(UUID(as_uuid=False), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id"],
            ["scientific_analysis_runs.collection_id", "scientific_analysis_runs.id"],
            ondelete="RESTRICT",
            name="fk_sci_ldsc_gc_run",
        ),
        ForeignKeyConstraint(
            ["collection_id", "phenotype_id"],
            ["scientific_phenotypes.collection_id", "scientific_phenotypes.id"],
            ondelete="RESTRICT",
            name="fk_sci_ldsc_gc_phenotype",
        ),
        ForeignKeyConstraint(
            ["collection_id", "other_phenotype_id"],
            ["scientific_phenotypes.collection_id", "scientific_phenotypes.id"],
            ondelete="RESTRICT",
            name="fk_sci_ldsc_gc_other_phenotype",
        ),
        UniqueConstraint(
            "collection_id",
            "analysis_run_id",
            "source_record_id",
            name="uq_sci_ldsc_gc_source",
        ),
        Index("ix_sci_ldsc_gc_source", "source_record_id"),
        Index(
            "ix_sci_ldsc_gc_phenotype",
            "collection_id",
            "analysis_run_id",
            "phenotype_id",
        ),
        Index(
            "ix_sci_ldsc_gc_other_phenotype",
            "collection_id",
            "analysis_run_id",
            "other_phenotype_id",
        ),
    )


class ScientificLdscHeritabilityLink(ScientificIdentityMixin, Base):
    """Phenotype evidence backed by a supplied heritability observation."""

    __tablename__ = "scientific_ldsc_heritability_links"

    collection_id = Column(UUID(as_uuid=False), nullable=False)
    analysis_run_id = Column(UUID(as_uuid=False), nullable=False)
    source_record_id = Column(
        BigInteger,
        ForeignKey(
            "target_ldsc_partitioned_heritability.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    phenotype_id = Column(UUID(as_uuid=False), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id"],
            ["scientific_analysis_runs.collection_id", "scientific_analysis_runs.id"],
            ondelete="RESTRICT",
            name="fk_sci_ldsc_ph_run",
        ),
        ForeignKeyConstraint(
            ["collection_id", "phenotype_id"],
            ["scientific_phenotypes.collection_id", "scientific_phenotypes.id"],
            ondelete="RESTRICT",
            name="fk_sci_ldsc_ph_phenotype",
        ),
        UniqueConstraint(
            "collection_id",
            "analysis_run_id",
            "source_record_id",
            name="uq_sci_ldsc_ph_source",
        ),
        Index("ix_sci_ldsc_ph_source", "source_record_id"),
        Index(
            "ix_sci_ldsc_ph_phenotype",
            "collection_id",
            "analysis_run_id",
            "phenotype_id",
        ),
    )


class ScientificMetaSpecificLink(ScientificIdentityMixin, Base):
    """Variant-phenotype evidence backed by a meta-analysis observation."""

    __tablename__ = "scientific_meta_specific_links"

    collection_id = Column(UUID(as_uuid=False), nullable=False)
    analysis_run_id = Column(UUID(as_uuid=False), nullable=False)
    source_record_id = Column(
        BigInteger,
        ForeignKey("target_meta_analysis_specific.id", ondelete="RESTRICT"),
        nullable=False,
    )
    variant_id = Column(UUID(as_uuid=False), nullable=False)
    phenotype_id = Column(UUID(as_uuid=False), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id"],
            ["scientific_analysis_runs.collection_id", "scientific_analysis_runs.id"],
            ondelete="RESTRICT",
            name="fk_sci_meta_specific_run",
        ),
        ForeignKeyConstraint(
            ["collection_id", "variant_id"],
            ["scientific_variants.collection_id", "scientific_variants.id"],
            ondelete="RESTRICT",
            name="fk_sci_meta_specific_variant",
        ),
        ForeignKeyConstraint(
            ["collection_id", "phenotype_id"],
            ["scientific_phenotypes.collection_id", "scientific_phenotypes.id"],
            ondelete="RESTRICT",
            name="fk_sci_meta_specific_phenotype",
        ),
        UniqueConstraint(
            "collection_id",
            "analysis_run_id",
            "source_record_id",
            name="uq_sci_meta_specific_source",
        ),
        Index("ix_sci_meta_specific_source", "source_record_id"),
        Index(
            "ix_sci_meta_specific_variant",
            "collection_id",
            "analysis_run_id",
            "variant_id",
        ),
        Index(
            "ix_sci_meta_specific_phenotype",
            "collection_id",
            "analysis_run_id",
            "phenotype_id",
        ),
    )


class ScientificMetaClumpedLink(ScientificIdentityMixin, Base):
    """Variant-phenotype evidence backed by a meta-analysis observation."""

    __tablename__ = "scientific_meta_clumped_links"

    collection_id = Column(UUID(as_uuid=False), nullable=False)
    analysis_run_id = Column(UUID(as_uuid=False), nullable=False)
    source_record_id = Column(
        BigInteger,
        ForeignKey("target_meta_analysis_clumped.id", ondelete="RESTRICT"),
        nullable=False,
    )
    variant_id = Column(UUID(as_uuid=False), nullable=False)
    phenotype_id = Column(UUID(as_uuid=False), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(
            ["collection_id", "analysis_run_id"],
            ["scientific_analysis_runs.collection_id", "scientific_analysis_runs.id"],
            ondelete="RESTRICT",
            name="fk_sci_meta_clumped_run",
        ),
        ForeignKeyConstraint(
            ["collection_id", "variant_id"],
            ["scientific_variants.collection_id", "scientific_variants.id"],
            ondelete="RESTRICT",
            name="fk_sci_meta_clumped_variant",
        ),
        ForeignKeyConstraint(
            ["collection_id", "phenotype_id"],
            ["scientific_phenotypes.collection_id", "scientific_phenotypes.id"],
            ondelete="RESTRICT",
            name="fk_sci_meta_clumped_phenotype",
        ),
        UniqueConstraint(
            "collection_id",
            "analysis_run_id",
            "source_record_id",
            name="uq_sci_meta_clumped_source",
        ),
        Index("ix_sci_meta_clumped_source", "source_record_id"),
        Index(
            "ix_sci_meta_clumped_variant",
            "collection_id",
            "analysis_run_id",
            "variant_id",
        ),
        Index(
            "ix_sci_meta_clumped_phenotype",
            "collection_id",
            "analysis_run_id",
            "phenotype_id",
        ),
    )
