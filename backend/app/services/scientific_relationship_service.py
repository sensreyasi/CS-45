"""Authorized scientific relationship staging without implicit commits.

Callers must supply the verified request principal and own the transaction.
Analysis membership is explicit; matching filenames never establish it.
"""

import json
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select

from app.auth.resource_policy import DatabaseAuthorizationPolicy
from app.models import scientific_relationship_models as models
from app.models.database_models import (
    BurdenBinningRecord,
    ClusterTraitRecord,
    ClusterVariantTraitRecord,
    GeneAnnotationRecord,
    GeneIdentifierMappingRecord,
    GeneSummaryRecord,
    HugeCommonRecord,
    HugeRareRecord,
    IngestionJob,
    LdscGeneticCorrelationRecord,
    LdscPartitionedHeritabilityRecord,
    MetaAnalysisClumpedRecord,
    MetaAnalysisSpecificRecord,
    NearestGeneRecord,
    TargetProfileVersionModel,
    WesGeneRecord,
)
from app.services.dataset_permission_service import SqlAlchemyDatasetScopeReader


class ScientificRelationshipIntegrityError(ValueError):
    """Source evidence does not support the proposed scientific relationship."""


def _uuid(value):
    return str(UUID(str(value)))


def _nonblank(value, name):
    if not isinstance(value, str):
        raise TypeError(f"{name} must be text")
    if not value.strip():
        raise ValueError(f"{name} must not be blank")
    return value


class ScientificRelationshipService:
    """Stage collection-owned relationships after source authorization."""

    def __init__(self, session, principal):
        self.session = session
        self.principal = principal
        self.policy = DatabaseAuthorizationPolicy(
            SqlAlchemyDatasetScopeReader(session)
        )

    def _require_writer(self):
        if self.principal.role != "ADMIN":
            raise HTTPException(
                status_code=403, detail="Insufficient permissions"
            )

    def _owned_run(self, collection_id, analysis_run_id):
        self._require_writer()
        collection_id = _uuid(collection_id)
        run_id = _uuid(analysis_run_id)

        collection = self.session.get(
            models.ScientificCollection, collection_id
        )
        if collection is None or collection.owner_sub != self.principal.sub:
            raise HTTPException(
                status_code=404, detail="Scientific collection not found"
            )

        run = self.session.scalar(
            select(models.ScientificAnalysisRun)
            .where(
                models.ScientificAnalysisRun.id == run_id,
                models.ScientificAnalysisRun.collection_id == collection_id,
            )
            .with_for_update()
        )
        if run is None:
            raise HTTPException(
                status_code=404, detail="Scientific analysis not found"
            )
        return run

    def _authorized_completed_job(self, job_id):
        job_id = _uuid(job_id)
        self.policy.require_job_read(self.principal, job_id)
        job = self.session.get(IngestionJob, job_id)
        if job is None:
            raise HTTPException(
                status_code=404, detail="Ingestion job not found"
            )
        if job.status not in {"completed", "completed_with_errors"}:
            raise ScientificRelationshipIntegrityError(
                "Only completed source jobs may be linked"
            )
        return job

    def _source_member(self, run, row, target_kind):
        job = self._authorized_completed_job(row.job_id)
        membership = self.session.get(
            models.ScientificRunJob,
            (run.collection_id, run.id, job.job_id),
        )
        if membership is None:
            raise ScientificRelationshipIntegrityError(
                "Source job is not explicitly registered in this analysis"
            )

        version = self.session.get(
            TargetProfileVersionModel, job.target_profile_version_id
        )
        if (
            version is None
            or version.target_kind != target_kind
            or row.target_profile_version_id != job.target_profile_version_id
            or row.schema_configuration_version_id
            != job.schema_configuration_version_id
        ):
            raise ScientificRelationshipIntegrityError(
                "Source lineage does not match the pinned job versions"
            )
        return job

    def _get_or_create(self, model, **identity):
        row = self.session.scalar(select(model).filter_by(**identity))
        if row is None:
            row = model(**identity)
            self.session.add(row)
            self.session.flush()
        return row

    def create_analysis(self, *, collection_name, run_key, description=None):
        self._require_writer()
        collection_name = _nonblank(collection_name, "collection_name")
        run_key = _nonblank(run_key, "run_key")

        collection = self._get_or_create(
            models.ScientificCollection,
            owner_sub=self.principal.sub,
            name=collection_name,
        )
        run = self.session.scalar(
            select(models.ScientificAnalysisRun)
            .where(
                models.ScientificAnalysisRun.collection_id == collection.id,
                models.ScientificAnalysisRun.run_key == run_key,
            )
            .with_for_update()
        )
        if run is None:
            run = models.ScientificAnalysisRun(
                collection_id=collection.id,
                run_key=run_key,
                description=description,
            )
            self.session.add(run)
            self.session.flush()
        return collection, run

    def register_job(self, *, collection_id, analysis_run_id, job_id):
        run = self._owned_run(collection_id, analysis_run_id)
        job = self._authorized_completed_job(job_id)
        return self._get_or_create(
            models.ScientificRunJob,
            collection_id=run.collection_id,
            analysis_run_id=run.id,
            job_id=job.job_id,
        )

    def link_gene_mapping(
        self, *, collection_id, analysis_run_id, source_record_id,
    ):
        run = self._owned_run(collection_id, analysis_run_id)
        if type(source_record_id) is not int or source_record_id < 1:
            raise ValueError("source_record_id must be positive")

        row = self.session.get(GeneIdentifierMappingRecord, source_record_id)
        if row is None:
            raise HTTPException(
                status_code=404, detail="Source observation not found"
            )
        self._source_member(run, row, "gene_identifier_mapping")

        accession = _nonblank(row.ensembl_id, "ensembl_id")
        symbol = _nonblank(row.gene_symbol, "gene_symbol")
        gene = self._get_or_create(
            models.ScientificGene,
            collection_id=run.collection_id,
            namespace="ensembl_gene",
            accession=accession,
        )
        self._get_or_create(
            models.ScientificGeneIdentifier,
            collection_id=run.collection_id,
            gene_id=gene.id,
            namespace="client_gene_symbol",
            identifier=symbol,
        )
        self._get_or_create(
            models.ScientificGeneIdentifier,
            collection_id=run.collection_id,
            gene_id=gene.id,
            namespace="ensembl_gene",
            identifier=accession,
        )

        existing = self.session.scalar(
            select(models.ScientificGeneMappingLink).filter_by(
                collection_id=run.collection_id,
                analysis_run_id=run.id,
                source_record_id=row.id,
            )
        )
        if existing is not None:
            if existing.gene_id != gene.id:
                raise ScientificRelationshipIntegrityError(
                    "Existing source link points to a different gene"
                )
            return existing

        link = models.ScientificGeneMappingLink(
            collection_id=run.collection_id,
            analysis_run_id=run.id,
            source_record_id=row.id,
            gene_id=gene.id,
        )
        self.session.add(link)
        self.session.flush()
        return link

    def link_results_observation(
        self,
        *,
        collection_id,
        analysis_run_id,
        target_kind,
        source_record_id,
        gene_mapping_link_id,
    ):
        """Stage one Results link using explicit, authorized gene evidence."""
        run = self._owned_run(collection_id, analysis_run_id)
        supported = {
            "gene_summary": (
                GeneSummaryRecord, models.ScientificGeneSummaryLink
            ),
            "cluster_trait": (
                ClusterTraitRecord, models.ScientificClusterTraitLink
            ),
            "cluster_variant_trait": (
                ClusterVariantTraitRecord, models.ScientificRawResultLink
            ),
        }
        if target_kind not in supported:
            raise ValueError("Unsupported Results target kind")
        if type(source_record_id) is not int or source_record_id < 1:
            raise ValueError("source_record_id must be positive")

        source_model, link_model = supported[target_kind]
        row = self.session.get(source_model, source_record_id)
        if row is None:
            raise HTTPException(
                status_code=404, detail="Source observation not found"
            )
        self._source_member(run, row, target_kind)

        evidence = self.session.get(
            models.ScientificGeneMappingLink, _uuid(gene_mapping_link_id)
        )
        if (
            evidence is None
            or evidence.collection_id != run.collection_id
            or evidence.analysis_run_id != run.id
        ):
            raise ScientificRelationshipIntegrityError(
                "Gene evidence must belong to the selected analysis"
            )

        mapping = self.session.get(
            GeneIdentifierMappingRecord, evidence.source_record_id
        )
        if mapping is None:
            raise ScientificRelationshipIntegrityError(
                "Gene evidence source is unavailable"
            )
        self._source_member(run, mapping, "gene_identifier_mapping")

        gene = self.session.get(models.ScientificGene, evidence.gene_id)
        if (
            gene is None
            or gene.collection_id != run.collection_id
            or gene.namespace != "ensembl_gene"
            or gene.accession != mapping.ensembl_id
            or row.gene_symbol != mapping.gene_symbol
        ):
            raise ScientificRelationshipIntegrityError(
                "Gene evidence does not match the Results observation"
            )

        chromosome = getattr(row, "chromosome", None)
        if chromosome is not None and chromosome != mapping.chromosome:
            raise ScientificRelationshipIntegrityError(
                "Gene and Results chromosome context disagree"
            )

        cluster = self._get_or_create(
            models.ScientificCluster,
            collection_id=run.collection_id,
            analysis_run_id=run.id,
            gene_id=gene.id,
            source_label=_nonblank(row.cluster_label, "cluster_label"),
        )
        label = _nonblank(row.phenotype, "phenotype")
        phenotype = self._get_or_create(
            models.ScientificPhenotype,
            collection_id=run.collection_id,
            namespace="client_results_label",
            identifier=label,
            display_name=label,
        )

        values = {
            "cluster_id": cluster.id,
            "phenotype_id": phenotype.id,
        }
        if target_kind == "cluster_variant_trait":
            variant = self._get_or_create(
                models.ScientificVariant,
                collection_id=run.collection_id,
                namespace=f"results_run:{run.id}:snp",
                identifier=_nonblank(row.snp, "snp"),
            )

            # Repeated SNP labels may span phenotypes, but their supplied
            # coordinate context must remain consistent within this run.
            previous = self.session.execute(
                select(
                    ClusterVariantTraitRecord.chromosome,
                    ClusterVariantTraitRecord.position,
                )
                .join(
                    models.ScientificRawResultLink,
                    models.ScientificRawResultLink.source_record_id
                    == ClusterVariantTraitRecord.id,
                )
                .where(
                    models.ScientificRawResultLink.collection_id
                    == run.collection_id,
                    models.ScientificRawResultLink.analysis_run_id == run.id,
                    models.ScientificRawResultLink.variant_id == variant.id,
                )
                .distinct()
            ).all()

            for previous_chromosome, previous_position in previous:
                if (
                    previous_position != row.position
                    or (
                        previous_chromosome is not None
                        and chromosome is not None
                        and previous_chromosome != chromosome
                    )
                ):
                    raise ScientificRelationshipIntegrityError(
                        "SNP identifier has conflicting coordinate evidence"
                    )
            values["variant_id"] = variant.id

        existing = self.session.scalar(
            select(link_model).filter_by(
                collection_id=run.collection_id,
                analysis_run_id=run.id,
                source_record_id=row.id,
            )
        )
        if existing is not None:
            if any(
                getattr(existing, name) != value
                for name, value in values.items()
            ):
                raise ScientificRelationshipIntegrityError(
                    "Existing observation link has different scientific identities"
                )
            return existing

        link = link_model(
            collection_id=run.collection_id,
            analysis_run_id=run.id,
            source_record_id=row.id,
            **values,
        )
        self.session.add(link)
        self.session.flush()
        return link

    def link_gene_annotation(
        self, *, collection_id, analysis_run_id, source_record_id,
    ):
        """Resolve supplied Ensembl identity; never infer identity from symbols."""
        run = self._owned_run(collection_id, analysis_run_id)
        if type(source_record_id) is not int or source_record_id < 1:
            raise ValueError("source_record_id must be positive")

        row = self.session.get(GeneAnnotationRecord, source_record_id)
        if row is None:
            raise HTTPException(
                status_code=404, detail="Source observation not found"
            )
        self._source_member(run, row, "gene_annotations")

        accession = row.ensembl_gene_id
        gene = None
        if accession is not None and accession.strip():
            gene = self._get_or_create(
                models.ScientificGene,
                collection_id=run.collection_id,
                namespace="ensembl_gene",
                accession=accession,
            )
            self._get_or_create(
                models.ScientificGeneIdentifier,
                collection_id=run.collection_id,
                gene_id=gene.id,
                namespace="ensembl_gene",
                identifier=accession,
            )
            self._get_or_create(
                models.ScientificGeneIdentifier,
                collection_id=run.collection_id,
                gene_id=gene.id,
                namespace="client_gene_symbol",
                identifier=_nonblank(row.gene_symbol, "gene_symbol"),
            )

        values = {
            "gene_id": gene.id if gene is not None else None,
            "resolution_method": (
                "source_ensembl" if gene is not None else "unresolved"
            ),
            "resolution_note": (
                None if gene is not None
                else "Source annotation does not supply a non-empty Ensembl gene ID"
            ),
        }

        existing = self.session.scalar(
            select(models.ScientificGeneAnnotationLink).filter_by(
                collection_id=run.collection_id,
                analysis_run_id=run.id,
                source_record_id=row.id,
            )
        )
        if existing is not None:
            if any(
                getattr(existing, name) != value
                for name, value in values.items()
            ):
                raise ScientificRelationshipIntegrityError(
                    "Existing annotation link has different resolution evidence"
                )
            return existing

        link = models.ScientificGeneAnnotationLink(
            collection_id=run.collection_id,
            analysis_run_id=run.id,
            source_record_id=row.id,
            **values,
        )
        self.session.add(link)
        self.session.flush()
        return link


    def link_nearest_gene(
        self, *, collection_id, analysis_run_id, source_record_id,
    ):
        """Stage a supplied nearest-gene association without inferred biology."""
        run = self._owned_run(collection_id, analysis_run_id)
        if type(source_record_id) is not int or source_record_id < 1:
            raise ValueError("source_record_id must be positive")

        row = self.session.get(NearestGeneRecord, source_record_id)
        if row is None:
            raise HTTPException(
                status_code=404, detail="Source observation not found"
            )
        self._source_member(run, row, "nearest_genes")

        gene = self._get_or_create(
            models.ScientificGene,
            collection_id=run.collection_id,
            namespace="ensembl_gene",
            accession=_nonblank(row.ensembl_gene_id, "ensembl_gene_id"),
        )
        self._get_or_create(
            models.ScientificGeneIdentifier,
            collection_id=run.collection_id,
            gene_id=gene.id,
            namespace="ensembl_gene",
            identifier=row.ensembl_gene_id,
        )
        variant = self._get_or_create(
            models.ScientificVariant,
            collection_id=run.collection_id,
            namespace=f"nearest_gene_run:{run.id}:varId",
            identifier=_nonblank(row.variant_id, "variant_id"),
        )

        existing = self.session.scalar(
            select(models.ScientificNearestGeneLink).filter_by(
                collection_id=run.collection_id,
                analysis_run_id=run.id,
                source_record_id=row.id,
            )
        )
        if existing is not None:
            if (
                existing.gene_id != gene.id
                or existing.variant_id != variant.id
            ):
                raise ScientificRelationshipIntegrityError(
                    "Existing nearest-gene link has different scientific identities"
                )
            return existing

        link = models.ScientificNearestGeneLink(
            collection_id=run.collection_id,
            analysis_run_id=run.id,
            source_record_id=row.id,
            variant_id=variant.id,
            gene_id=gene.id,
        )
        self.session.add(link)
        self.session.flush()
        return link


    def link_wes_observation(
        self, *, collection_id, analysis_run_id, source_record_id,
        gene_mapping_link_id=None,
    ):
        """Link WES evidence without guessing gene identity from a symbol."""
        run = self._owned_run(collection_id, analysis_run_id)
        if type(source_record_id) is not int or source_record_id < 1:
            raise ValueError("source_record_id must be positive")

        row = self.session.get(WesGeneRecord, source_record_id)
        if row is None:
            raise HTTPException(
                status_code=404, detail="Source observation not found"
            )
        self._source_member(run, row, "wes")

        gene_id = None
        evidence_id = None
        if gene_mapping_link_id is not None:
            evidence = self.session.get(
                models.ScientificGeneMappingLink,
                _uuid(gene_mapping_link_id),
            )
            if (
                evidence is None
                or evidence.collection_id != run.collection_id
                or evidence.analysis_run_id != run.id
            ):
                raise ScientificRelationshipIntegrityError(
                    "Gene evidence must belong to the selected analysis"
                )

            mapping = self.session.get(
                GeneIdentifierMappingRecord, evidence.source_record_id
            )
            if mapping is None:
                raise ScientificRelationshipIntegrityError(
                    "Gene evidence source is unavailable"
                )
            self._source_member(run, mapping, "gene_identifier_mapping")

            gene = self.session.get(models.ScientificGene, evidence.gene_id)
            if (
                gene is None
                or gene.collection_id != run.collection_id
                or gene.namespace != "ensembl_gene"
                or gene.accession != mapping.ensembl_id
                or row.gene_symbol != mapping.gene_symbol
            ):
                raise ScientificRelationshipIntegrityError(
                    "Gene evidence does not match the WES observation"
                )
            gene_id = gene.id
            evidence_id = evidence.id

        label = _nonblank(row.phenotype, "phenotype")
        phenotype = self._get_or_create(
            models.ScientificPhenotype,
            collection_id=run.collection_id,
            namespace="client_results_label",
            identifier=label,
            display_name=label,
        )
        values = {
            "gene_id": gene_id,
            "phenotype_id": phenotype.id,
            "gene_mapping_link_id": evidence_id,
            "resolution_method": (
                "gene_mapping" if evidence_id is not None else "unresolved"
            ),
            "resolution_note": (
                None if evidence_id is not None
                else "No explicit gene-mapping evidence supplied"
            ),
        }

        existing = self.session.scalar(
            select(models.ScientificWesLink).filter_by(
                collection_id=run.collection_id,
                analysis_run_id=run.id,
                source_record_id=row.id,
            )
        )
        if existing is not None:
            if any(
                getattr(existing, name) != value
                for name, value in values.items()
            ):
                raise ScientificRelationshipIntegrityError(
                    "Existing WES link has different resolution evidence"
                )
            return existing

        link = models.ScientificWesLink(
            collection_id=run.collection_id,
            analysis_run_id=run.id,
            source_record_id=row.id,
            **values,
        )
        self.session.add(link)
        self.session.flush()
        return link


    def link_burden_observation(
        self, *, collection_id, analysis_run_id, source_record_id,
    ):
        """Link an authorized burden observation using supplied identities."""
        run = self._owned_run(collection_id, analysis_run_id)
        if type(source_record_id) is not int or source_record_id < 1:
            raise ValueError("source_record_id must be positive")

        row = self.session.get(BurdenBinningRecord, source_record_id)
        if row is None:
            raise HTTPException(
                status_code=404, detail="Source observation not found"
            )
        self._source_member(run, row, "burden_binning")

        accession = _nonblank(row.ensembl_gene_id, "ensembl_gene_id")
        gene = self._get_or_create(
            models.ScientificGene,
            collection_id=run.collection_id,
            namespace="ensembl_gene",
            accession=accession,
        )
        self._get_or_create(
            models.ScientificGeneIdentifier,
            collection_id=run.collection_id,
            gene_id=gene.id,
            namespace="ensembl_gene",
            identifier=accession,
        )
        self._get_or_create(
            models.ScientificGeneIdentifier,
            collection_id=run.collection_id,
            gene_id=gene.id,
            namespace="client_gene_symbol",
            identifier=_nonblank(row.gene_symbol, "gene_symbol"),
        )
        variant = self._get_or_create(
            models.ScientificVariant,
            collection_id=run.collection_id,
            namespace=f"burden_run:{run.id}:varId",
            identifier=_nonblank(row.variant_id, "variant_id"),
        )

        existing = self.session.scalar(
            select(models.ScientificBurdenBinningLink).filter_by(
                collection_id=run.collection_id,
                analysis_run_id=run.id,
                source_record_id=row.id,
            )
        )
        if existing is not None:
            if (
                existing.gene_id != gene.id
                or existing.variant_id != variant.id
            ):
                raise ScientificRelationshipIntegrityError(
                    "Existing burden link has different scientific identities"
                )
            return existing

        link = models.ScientificBurdenBinningLink(
            collection_id=run.collection_id,
            analysis_run_id=run.id,
            source_record_id=row.id,
            gene_id=gene.id,
            variant_id=variant.id,
        )
        self.session.add(link)
        self.session.flush()
        return link


    def link_ldsc_correlation(
        self, *, collection_id, analysis_run_id, source_record_id,
    ):
        """Stage ordered phenotype-pair evidence from an authorized source."""
        run = self._owned_run(collection_id, analysis_run_id)
        if type(source_record_id) is not int or source_record_id < 1:
            raise ValueError("source_record_id must be positive")

        row = self.session.get(LdscGeneticCorrelationRecord, source_record_id)
        if row is None:
            raise HTTPException(
                status_code=404, detail="Source observation not found"
            )
        self._source_member(run, row, "ldsc_genetic_correlation")

        identities = {}
        for source_field, target_field in (
            ("phenotype", "phenotype_id"),
            ("other_phenotype", "other_phenotype_id"),
        ):
            label = _nonblank(getattr(row, source_field), source_field)
            phenotype = self._get_or_create(
                models.ScientificPhenotype,
                collection_id=run.collection_id,
                namespace="client_results_label",
                identifier=label,
                display_name=label,
            )
            identities[target_field] = phenotype.id

        existing = self.session.scalar(
            select(models.ScientificLdscCorrelationLink).filter_by(
                collection_id=run.collection_id,
                analysis_run_id=run.id,
                source_record_id=row.id,
            )
        )
        if existing is not None:
            if any(
                getattr(existing, name) != value
                for name, value in identities.items()
            ):
                raise ScientificRelationshipIntegrityError(
                    "Existing LDSC link has different phenotype identities"
                )
            return existing

        link = models.ScientificLdscCorrelationLink(
            collection_id=run.collection_id,
            analysis_run_id=run.id,
            source_record_id=row.id,
            **identities,
        )
        self.session.add(link)
        self.session.flush()
        return link


    def link_ldsc_heritability(
        self, *, collection_id, analysis_run_id, source_record_id,
    ):
        """Stage phenotype evidence from an authorized heritability source."""
        run = self._owned_run(collection_id, analysis_run_id)
        if type(source_record_id) is not int or source_record_id < 1:
            raise ValueError("source_record_id must be positive")

        row = self.session.get(
            LdscPartitionedHeritabilityRecord, source_record_id
        )
        if row is None:
            raise HTTPException(
                status_code=404, detail="Source observation not found"
            )
        self._source_member(run, row, "ldsc_partitioned_heritability")

        label = _nonblank(row.phenotype, "phenotype")
        phenotype = self._get_or_create(
            models.ScientificPhenotype,
            collection_id=run.collection_id,
            namespace="client_results_label",
            identifier=label,
            display_name=label,
        )

        existing = self.session.scalar(
            select(models.ScientificLdscHeritabilityLink).filter_by(
                collection_id=run.collection_id,
                analysis_run_id=run.id,
                source_record_id=row.id,
            )
        )
        if existing is not None:
            if existing.phenotype_id != phenotype.id:
                raise ScientificRelationshipIntegrityError(
                    "Existing heritability link has a different phenotype"
                )
            return existing

        link = models.ScientificLdscHeritabilityLink(
            collection_id=run.collection_id,
            analysis_run_id=run.id,
            source_record_id=row.id,
            phenotype_id=phenotype.id,
        )
        self.session.add(link)
        self.session.flush()
        return link


    def link_meta_analysis_observation(
        self, *, collection_id, analysis_run_id, target_kind,
        source_record_id,
    ):
        """Stage authorized meta-analysis variant-phenotype evidence."""
        run = self._owned_run(collection_id, analysis_run_id)
        destinations = {
            "meta_analysis_specific": (
                MetaAnalysisSpecificRecord,
                models.ScientificMetaSpecificLink,
            ),
            "meta_analysis_clumped": (
                MetaAnalysisClumpedRecord,
                models.ScientificMetaClumpedLink,
            ),
        }
        if not isinstance(target_kind, str) or target_kind not in destinations:
            raise ValueError("Unsupported meta-analysis target kind")
        if type(source_record_id) is not int or source_record_id < 1:
            raise ValueError("source_record_id must be positive")

        source_model, link_model = destinations[target_kind]
        row = self.session.get(source_model, source_record_id)
        if row is None:
            raise HTTPException(
                status_code=404, detail="Source observation not found"
            )
        self._source_member(run, row, target_kind)

        variant_identifier = _nonblank(row.variant_id, "variant_id")
        phenotype_label = _nonblank(row.phenotype, "phenotype")
        ancestry = _nonblank(row.ancestry, "ancestry")
        meta_context = _nonblank(row.meta_type_context, "meta_type_context")
        if (
            target_kind == "meta_analysis_clumped"
            and row.meta_type != meta_context
        ):
            raise ScientificRelationshipIntegrityError(
                "Clumped meta type conflicts with its explicit context"
            )

        # JSON encoding keeps context boundaries unambiguous.
        namespace = "meta_analysis:" + json.dumps(
            [run.id, target_kind, ancestry, meta_context],
            separators=(",", ":"),
            ensure_ascii=True,
        )
        variant = self._get_or_create(
            models.ScientificVariant,
            collection_id=run.collection_id,
            namespace=namespace,
            identifier=variant_identifier,
        )
        phenotype = self._get_or_create(
            models.ScientificPhenotype,
            collection_id=run.collection_id,
            namespace="client_results_label",
            identifier=phenotype_label,
            display_name=phenotype_label,
        )

        existing = self.session.scalar(
            select(link_model).filter_by(
                collection_id=run.collection_id,
                analysis_run_id=run.id,
                source_record_id=row.id,
            )
        )
        if existing is not None:
            if (
                existing.variant_id != variant.id
                or existing.phenotype_id != phenotype.id
            ):
                raise ScientificRelationshipIntegrityError(
                    "Existing meta-analysis link has different identities"
                )
            return existing

        link = link_model(
            collection_id=run.collection_id,
            analysis_run_id=run.id,
            source_record_id=row.id,
            variant_id=variant.id,
            phenotype_id=phenotype.id,
        )
        self.session.add(link)
        self.session.flush()
        return link


    def link_huge_common(
        self, *, collection_id, analysis_run_id, source_record_id,
    ):
        """Stage HuGE common evidence using supplied scientific identifiers."""
        run = self._owned_run(collection_id, analysis_run_id)
        if type(source_record_id) is not int or source_record_id < 1:
            raise ValueError("source_record_id must be positive")
        row = self.session.get(HugeCommonRecord, source_record_id)
        if row is None:
            raise HTTPException(
                status_code=404, detail="Source observation not found"
            )
        self._source_member(run, row, "huge_common")

        gene = self._get_or_create(
            models.ScientificGene,
            collection_id=run.collection_id,
            namespace="ensembl_gene",
            accession=_nonblank(row.ensembl_id, "ensembl_id"),
        )
        self._get_or_create(
            models.ScientificGeneIdentifier,
            collection_id=run.collection_id,
            gene_id=gene.id,
            namespace="ensembl_gene",
            identifier=row.ensembl_id,
        )
        self._get_or_create(
            models.ScientificGeneIdentifier,
            collection_id=run.collection_id,
            gene_id=gene.id,
            namespace="client_gene_symbol",
            identifier=_nonblank(row.gene_symbol, "gene_symbol"),
        )
        label = _nonblank(row.phenotype, "phenotype")
        phenotype = self._get_or_create(
            models.ScientificPhenotype,
            collection_id=run.collection_id,
            namespace="client_results_label",
            identifier=label,
            display_name=label,
        )
        variant_id = None
        if row.causal_variant_id is not None:
            variant = self._get_or_create(
                models.ScientificVariant,
                collection_id=run.collection_id,
                namespace=f"huge_common_run:{run.id}:causal_variant_id",
                identifier=_nonblank(
                    row.causal_variant_id, "causal_variant_id"
                ),
            )
            variant_id = variant.id

        identities = {
            "gene_id": gene.id,
            "phenotype_id": phenotype.id,
            "variant_id": variant_id,
        }
        existing = self.session.scalar(
            select(models.ScientificHugeCommonLink).filter_by(
                collection_id=run.collection_id,
                analysis_run_id=run.id,
                source_record_id=row.id,
            )
        )
        if existing is not None:
            if any(
                getattr(existing, name) != value
                for name, value in identities.items()
            ):
                raise ScientificRelationshipIntegrityError(
                    "Existing HuGE common link has different identities"
                )
            return existing

        link = models.ScientificHugeCommonLink(
            collection_id=run.collection_id,
            analysis_run_id=run.id,
            source_record_id=row.id,
            **identities,
        )
        self.session.add(link)
        self.session.flush()
        return link


    def link_huge_rare(self, *, collection_id, analysis_run_id, source_record_id, gene_mapping_link_id=None):
        """Link HuGE rare evidence without guessing gene identity from a symbol."""
        run = self._owned_run(collection_id, analysis_run_id)
        if type(source_record_id) is not int or source_record_id < 1:
            raise ValueError('source_record_id must be positive')
        row = self.session.get(HugeRareRecord, source_record_id)
        if row is None:
            raise HTTPException(status_code=404, detail='Source observation not found')
        self._source_member(run, row, 'huge_rare')
        gene_id = None
        evidence_id = None
        if gene_mapping_link_id is not None:
            evidence = self.session.get(models.ScientificGeneMappingLink, _uuid(gene_mapping_link_id))
            if evidence is None or evidence.collection_id != run.collection_id or evidence.analysis_run_id != run.id:
                raise ScientificRelationshipIntegrityError('Gene evidence must belong to the selected analysis')
            mapping = self.session.get(GeneIdentifierMappingRecord, evidence.source_record_id)
            if mapping is None:
                raise ScientificRelationshipIntegrityError('Gene evidence source is unavailable')
            self._source_member(run, mapping, 'gene_identifier_mapping')
            gene = self.session.get(models.ScientificGene, evidence.gene_id)
            if gene is None or gene.collection_id != run.collection_id or gene.namespace != 'ensembl_gene' or (gene.accession != mapping.ensembl_id) or (row.gene_symbol != mapping.gene_symbol):
                raise ScientificRelationshipIntegrityError('Gene evidence does not match the HuGE rare observation')
            gene_id = gene.id
            evidence_id = evidence.id
        label = _nonblank(row.phenotype, 'phenotype')
        phenotype = self._get_or_create(models.ScientificPhenotype, collection_id=run.collection_id, namespace='client_results_label', identifier=label, display_name=label)
        values = {'gene_id': gene_id, 'phenotype_id': phenotype.id, 'gene_mapping_link_id': evidence_id, 'resolution_method': 'gene_mapping' if evidence_id is not None else 'unresolved', 'resolution_note': None if evidence_id is not None else 'No explicit gene-mapping evidence supplied'}
        existing = self.session.scalar(select(models.ScientificHugeRareLink).filter_by(collection_id=run.collection_id, analysis_run_id=run.id, source_record_id=row.id))
        if existing is not None:
            if any((getattr(existing, name) != value for name, value in values.items())):
                raise ScientificRelationshipIntegrityError('Existing HuGE rare link has different resolution evidence')
            return existing
        link = models.ScientificHugeRareLink(collection_id=run.collection_id, analysis_run_id=run.id, source_record_id=row.id, **values)
        self.session.add(link)
        self.session.flush()
        return link
