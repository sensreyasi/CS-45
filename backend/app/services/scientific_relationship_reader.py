"""Authorized, paginated scientific Results joins."""

from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from app.auth.resource_policy import DatabaseAuthorizationPolicy
from app.models import scientific_relationship_models as models
from app.models.database_models import (
    BurdenBinningRecord,
    ClusterTraitRecord,
    ClusterVariantTraitRecord,
    GeneAnnotationRecord,
    GeneSummaryRecord,
    HugeCommonRecord,
    HugeRareRecord,
    LdscGeneticCorrelationRecord,
    LdscPartitionedHeritabilityRecord,
    MetaAnalysisClumpedRecord,
    MetaAnalysisSpecificRecord,
    NearestGeneRecord,
    WesGeneRecord,
    WesMaskRecord,
)
from app.services.dataset_permission_service import SqlAlchemyDatasetScopeReader
from app.services.scientific_target_repository import LINEAGE_COLUMNS

RESULT_SOURCES = {
    "gene_summary": (GeneSummaryRecord, models.ScientificGeneSummaryLink),
    "cluster_trait": (ClusterTraitRecord, models.ScientificClusterTraitLink),
    "cluster_variant_trait": (
        ClusterVariantTraitRecord, models.ScientificRawResultLink,
    ),
}


class ScientificRelationshipReader:
    """Require source-job access before returning linked scientific data."""

    def __init__(self, session):
        self.session = session
        self.policy = DatabaseAuthorizationPolicy(
            SqlAlchemyDatasetScopeReader(session)
        )

    def _authorized_jobs(self, principal, collection_id, analysis_run_id):
        if principal.role not in ("ADMIN", "VIEWER"):
            raise HTTPException(
                status_code=403, detail="Insufficient permissions"
            )

        run = self.session.scalar(
            select(models.ScientificAnalysisRun).where(
                models.ScientificAnalysisRun.id == analysis_run_id,
                models.ScientificAnalysisRun.collection_id == collection_id,
            )
        )
        if run is None:
            raise HTTPException(
                status_code=404, detail="Scientific analysis not found"
            )

        job_ids = list(self.session.scalars(
            select(models.ScientificRunJob.job_id).where(
                models.ScientificRunJob.collection_id == collection_id,
                models.ScientificRunJob.analysis_run_id == analysis_run_id,
            )
        ))
        if not job_ids:
            raise HTTPException(
                status_code=404, detail="Scientific analysis not found"
            )

        for job_id in job_ids:
            try:
                self.policy.require_job_read(principal, job_id)
            except HTTPException as exc:
                if exc.status_code == 404:
                    raise HTTPException(
                        status_code=404,
                        detail="Scientific analysis not found",
                    ) from exc
                raise

        # Freeze the authorized set for subsequent queries in this request.
        return job_ids

    def get_page(
        self,
        principal,
        *,
        collection_id,
        analysis_run_id,
        ensembl_id,
        target_kind="cluster_variant_trait",
        limit=20,
        offset=0,
    ):
        if target_kind not in RESULT_SOURCES:
            raise ValueError("Unsupported Results target kind")
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        if type(offset) is not int or offset < 0:
            raise ValueError("offset must be non-negative")
        if not isinstance(ensembl_id, str) or not ensembl_id.strip():
            raise ValueError("ensembl_id must be non-empty text")

        collection_id = str(UUID(str(collection_id)))
        analysis_run_id = str(UUID(str(analysis_run_id)))
        allowed_jobs = self._authorized_jobs(
            principal, collection_id, analysis_run_id
        )

        source, link = RESULT_SOURCES[target_kind]
        cluster = models.ScientificCluster
        gene = models.ScientificGene
        phenotype = models.ScientificPhenotype
        variant = models.ScientificVariant

        statement = (
            select(
                source,
                gene.accession.label("ensembl_gene"),
                cluster.id.label("cluster_id"),
                cluster.source_label.label("cluster_label"),
                phenotype.id.label("phenotype_id"),
                phenotype.identifier.label("phenotype_identifier"),
            )
            .select_from(link)
            .join(source, source.id == link.source_record_id)
            .join(cluster, cluster.id == link.cluster_id)
            .join(gene, gene.id == cluster.gene_id)
            .join(phenotype, phenotype.id == link.phenotype_id)
            .where(
                link.collection_id == collection_id,
                link.analysis_run_id == analysis_run_id,
                source.job_id.in_(allowed_jobs),
                gene.namespace == "ensembl_gene",
                gene.accession == ensembl_id,
            )
        )
        if target_kind == "cluster_variant_trait":
            statement = (
                statement
                .add_columns(
                    variant.id.label("variant_id"),
                    variant.identifier.label("variant_identifier"),
                    variant.namespace.label("variant_namespace"),
                )
                .join(variant, variant.id == link.variant_id)
            )

        total = self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        rows = self.session.execute(
            statement
            .order_by(source.job_id, source.source_record_number, source.id)
            .limit(limit)
            .offset(offset)
        ).all()

        records = []
        for result in rows:
            observation = result[0]
            values = {}
            for column in source.__table__.columns:
                if column.name in LINEAGE_COLUMNS:
                    continue
                value = getattr(observation, column.name)
                values[column.name] = (
                    str(value) if isinstance(value, Decimal) else value
                )

            identities = dict(result._mapping)
            identities.pop(source.__name__, None)
            records.append({
                "source_record_id": observation.id,
                "job_id": observation.job_id,
                "source_record_number": observation.source_record_number,
                "source_line": observation.source_line,
                "schema_configuration_version_id": (
                    observation.schema_configuration_version_id
                ),
                "target_profile_version_id": observation.target_profile_version_id,
                "identities": identities,
                "values": values,
            })

        return {
            "collection_id": collection_id,
            "analysis_run_id": analysis_run_id,
            "ensembl_id": ensembl_id,
            "target_kind": target_kind,
            "total": int(total or 0),
            "limit": limit,
            "offset": offset,
            "records": records,
        }

    def get_annotation_page(
        self,
        principal,
        *,
        collection_id,
        analysis_run_id,
        ensembl_id=None,
        resolution_method=None,
        limit=20,
        offset=0,
    ):
        """Read authorized annotation evidence, including unresolved entries."""
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        if type(offset) is not int or offset < 0:
            raise ValueError("offset must be non-negative")
        if resolution_method not in (None, "source_ensembl", "unresolved"):
            raise ValueError("Unsupported resolution method")
        if ensembl_id is not None and (
            not isinstance(ensembl_id, str) or not ensembl_id.strip()
        ):
            raise ValueError("ensembl_id must be non-empty text")

        collection_id = str(UUID(str(collection_id)))
        analysis_run_id = str(UUID(str(analysis_run_id)))
        allowed_jobs = self._authorized_jobs(
            principal, collection_id, analysis_run_id
        )

        source = GeneAnnotationRecord
        link = models.ScientificGeneAnnotationLink
        gene = models.ScientificGene
        statement = (
            select(
                source,
                link.resolution_method,
                link.resolution_note,
                gene.id.label("gene_id"),
                gene.accession.label("ensembl_gene"),
            )
            .select_from(link)
            .join(source, source.id == link.source_record_id)
            .outerjoin(gene, gene.id == link.gene_id)
            .where(
                link.collection_id == collection_id,
                link.analysis_run_id == analysis_run_id,
                source.job_id.in_(allowed_jobs),
            )
        )
        if resolution_method is not None:
            statement = statement.where(
                link.resolution_method == resolution_method
            )
        if ensembl_id is not None:
            statement = statement.where(
                gene.namespace == "ensembl_gene",
                gene.accession == ensembl_id,
            )

        total = self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        rows = self.session.execute(
            statement
            .order_by(source.job_id, source.source_record_number, source.id)
            .limit(limit)
            .offset(offset)
        ).all()

        records = []
        for result in rows:
            row = result[0]
            records.append({
                "source_record_id": row.id,
                "job_id": row.job_id,
                "source_record_number": row.source_record_number,
                "source_line": row.source_line,
                "schema_configuration_version_id": (
                    row.schema_configuration_version_id
                ),
                "target_profile_version_id": row.target_profile_version_id,
                "identities": {
                    "gene_id": result._mapping["gene_id"],
                    "ensembl_gene": result._mapping["ensembl_gene"],
                },
                "resolution_method": result._mapping["resolution_method"],
                "resolution_note": result._mapping["resolution_note"],
                "values": {
                    column.name: getattr(row, column.name)
                    for column in source.__table__.columns
                    if column.name not in LINEAGE_COLUMNS
                },
            })

        return {
            "collection_id": collection_id,
            "analysis_run_id": analysis_run_id,
            "target_kind": "gene_annotations",
            "ensembl_id": ensembl_id,
            "resolution_method": resolution_method,
            "total": int(total or 0),
            "limit": limit,
            "offset": offset,
            "records": records,
        }


    def get_nearest_gene_page(
        self, principal, *, collection_id, analysis_run_id,
        ensembl_id=None, variant_identifier=None, limit=20, offset=0,
    ):
        """Read supplied associations after checking source-job permissions."""
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        if type(offset) is not int or offset < 0:
            raise ValueError("offset must be non-negative")
        for name, value in (
            ("ensembl_id", ensembl_id),
            ("variant_identifier", variant_identifier),
        ):
            if value is not None and (
                not isinstance(value, str) or not value.strip()
            ):
                raise ValueError(f"{name} must be non-empty text")

        collection_id = str(UUID(str(collection_id)))
        analysis_run_id = str(UUID(str(analysis_run_id)))
        allowed_jobs = self._authorized_jobs(
            principal, collection_id, analysis_run_id
        )

        source = NearestGeneRecord
        link = models.ScientificNearestGeneLink
        gene = models.ScientificGene
        variant = models.ScientificVariant
        statement = (
            select(
                source,
                gene.id.label("gene_id"),
                gene.accession.label("ensembl_gene"),
                variant.id.label("variant_id"),
                variant.identifier.label("variant_identifier"),
                variant.namespace.label("variant_namespace"),
            )
            .select_from(link)
            .join(source, source.id == link.source_record_id)
            .join(gene, gene.id == link.gene_id)
            .join(variant, variant.id == link.variant_id)
            .where(
                link.collection_id == collection_id,
                link.analysis_run_id == analysis_run_id,
                source.job_id.in_(allowed_jobs),
            )
        )
        if ensembl_id is not None:
            statement = statement.where(
                gene.namespace == "ensembl_gene",
                gene.accession == ensembl_id,
            )
        if variant_identifier is not None:
            statement = statement.where(
                variant.identifier == variant_identifier
            )

        total = self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        rows = self.session.execute(
            statement
            .order_by(source.job_id, source.source_record_number, source.id)
            .limit(limit)
            .offset(offset)
        ).all()

        records = []
        for result in rows:
            row = result[0]
            identities = {
                name: result._mapping[name]
                for name in (
                    "gene_id", "ensembl_gene", "variant_id",
                    "variant_identifier", "variant_namespace",
                )
            }
            records.append({
                "source_record_id": row.id,
                "job_id": row.job_id,
                "source_record_number": row.source_record_number,
                "source_line": row.source_line,
                "schema_configuration_version_id": (
                    row.schema_configuration_version_id
                ),
                "target_profile_version_id": row.target_profile_version_id,
                "identities": identities,
                "values": {
                    "variant_id": row.variant_id,
                    "ensembl_gene_id": row.ensembl_gene_id,
                },
            })

        return {
            "collection_id": collection_id,
            "analysis_run_id": analysis_run_id,
            "target_kind": "nearest_genes",
            "ensembl_id": ensembl_id,
            "variant_identifier": variant_identifier,
            "total": int(total or 0),
            "limit": limit,
            "offset": offset,
            "records": records,
        }


    def get_wes_page(
        self, principal, *, collection_id, analysis_run_id,
        ensembl_id=None, gene_symbol=None, resolution_method=None,
        limit=20, offset=0,
    ):
        """Read WES evidence with ordered masks and source authorization."""
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        if type(offset) is not int or offset < 0:
            raise ValueError("offset must be non-negative")
        if resolution_method not in (None, "gene_mapping", "unresolved"):
            raise ValueError("Unsupported resolution method")
        for name, value in (("ensembl_id", ensembl_id), ("gene_symbol", gene_symbol)):
            if value is not None and (
                not isinstance(value, str) or not value.strip()
            ):
                raise ValueError(f"{name} must be non-empty text")

        collection_id = str(UUID(str(collection_id)))
        analysis_run_id = str(UUID(str(analysis_run_id)))
        allowed_jobs = self._authorized_jobs(
            principal, collection_id, analysis_run_id
        )

        source = WesGeneRecord
        link = models.ScientificWesLink
        gene = models.ScientificGene
        phenotype = models.ScientificPhenotype
        statement = (
            select(
                source,
                gene.id.label("gene_id"),
                gene.accession.label("ensembl_gene"),
                phenotype.id.label("phenotype_id"),
                phenotype.identifier.label("phenotype_identifier"),
                link.gene_mapping_link_id,
                link.resolution_method,
                link.resolution_note,
            )
            .select_from(link)
            .join(source, source.id == link.source_record_id)
            .outerjoin(gene, gene.id == link.gene_id)
            .join(phenotype, phenotype.id == link.phenotype_id)
            .where(
                link.collection_id == collection_id,
                link.analysis_run_id == analysis_run_id,
                source.job_id.in_(allowed_jobs),
            )
        )
        if ensembl_id is not None:
            statement = statement.where(
                gene.namespace == "ensembl_gene",
                gene.accession == ensembl_id,
            )
        if gene_symbol is not None:
            statement = statement.where(source.gene_symbol == gene_symbol)
        if resolution_method is not None:
            statement = statement.where(link.resolution_method == resolution_method)

        total = self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        rows = self.session.execute(
            statement.order_by(
                source.job_id, source.source_record_number, source.id
            ).limit(limit).offset(offset)
        ).all()

        masks_by_parent = {}
        if rows:
            masks = self.session.scalars(
                select(WesMaskRecord)
                .where(WesMaskRecord.parent_id.in_([result[0].id for result in rows]))
                .order_by(WesMaskRecord.parent_id, WesMaskRecord.mask_index)
            ).all()
            for mask in masks:
                values = {}
                for column in WesMaskRecord.__table__.columns:
                    if column.name in {"id", "parent_id"}:
                        continue
                    value = getattr(mask, column.name)
                    values[column.name] = (
                        str(value) if isinstance(value, Decimal) else value
                    )
                masks_by_parent.setdefault(mask.parent_id, []).append(values)

        records = []
        for result in rows:
            row = result[0]
            evidence = result._mapping
            values = {}
            for column in source.__table__.columns:
                if column.name in LINEAGE_COLUMNS:
                    continue
                value = getattr(row, column.name)
                values[column.name] = (
                    str(value) if isinstance(value, Decimal) else value
                )
            values["masks"] = masks_by_parent.get(row.id, [])
            records.append({
                "source_record_id": row.id,
                "job_id": row.job_id,
                "source_record_number": row.source_record_number,
                "source_line": row.source_line,
                "schema_configuration_version_id": row.schema_configuration_version_id,
                "target_profile_version_id": row.target_profile_version_id,
                "identities": {
                    name: evidence[name]
                    for name in (
                        "gene_id", "ensembl_gene", "phenotype_id",
                        "phenotype_identifier",
                    )
                },
                "gene_mapping_link_id": evidence["gene_mapping_link_id"],
                "resolution_method": evidence["resolution_method"],
                "resolution_note": evidence["resolution_note"],
                "values": values,
            })

        return {
            "collection_id": collection_id,
            "analysis_run_id": analysis_run_id,
            "target_kind": "wes",
            "ensembl_id": ensembl_id,
            "gene_symbol": gene_symbol,
            "resolution_method": resolution_method,
            "total": int(total or 0),
            "limit": limit,
            "offset": offset,
            "records": records,
        }


    def get_burden_page(
        self, principal, *, collection_id, analysis_run_id,
        ensembl_id=None, variant_identifier=None, transcript_id=None,
        burden_bin_id=None, limit=20, offset=0,
    ):
        """Read source-authorized burden annotations with exact statistics."""
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        if type(offset) is not int or offset < 0:
            raise ValueError("offset must be non-negative")

        filters = {
            "ensembl_id": ensembl_id,
            "variant_identifier": variant_identifier,
            "transcript_id": transcript_id,
            "burden_bin_id": burden_bin_id,
        }
        for name, value in filters.items():
            if value is not None and (
                not isinstance(value, str) or not value.strip()
            ):
                raise ValueError(f"{name} must be non-empty text")

        collection_id = str(UUID(str(collection_id)))
        analysis_run_id = str(UUID(str(analysis_run_id)))
        allowed_jobs = self._authorized_jobs(
            principal, collection_id, analysis_run_id
        )

        source = BurdenBinningRecord
        link = models.ScientificBurdenBinningLink
        gene = models.ScientificGene
        variant = models.ScientificVariant
        statement = (
            select(
                source,
                gene.id.label("gene_id"),
                gene.accession.label("ensembl_gene"),
                variant.id.label("variant_id"),
                variant.identifier.label("variant_identifier"),
                variant.namespace.label("variant_namespace"),
            )
            .select_from(link)
            .join(source, source.id == link.source_record_id)
            .join(gene, gene.id == link.gene_id)
            .join(variant, variant.id == link.variant_id)
            .where(
                link.collection_id == collection_id,
                link.analysis_run_id == analysis_run_id,
                source.job_id.in_(allowed_jobs),
            )
        )
        if ensembl_id is not None:
            statement = statement.where(
                gene.namespace == "ensembl_gene", gene.accession == ensembl_id
            )
        if variant_identifier is not None:
            statement = statement.where(variant.identifier == variant_identifier)
        if transcript_id is not None:
            statement = statement.where(source.transcript_id == transcript_id)
        if burden_bin_id is not None:
            statement = statement.where(source.burden_bin_id == burden_bin_id)

        total = self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        rows = self.session.execute(
            statement.order_by(
                source.job_id, source.source_record_number, source.id
            ).limit(limit).offset(offset)
        ).all()

        records = []
        for result in rows:
            row = result[0]
            values = {}
            for column in source.__table__.columns:
                if column.name in LINEAGE_COLUMNS:
                    continue
                value = getattr(row, column.name)
                values[column.name] = (
                    str(value) if isinstance(value, Decimal) else value
                )
            records.append({
                "source_record_id": row.id,
                "job_id": row.job_id,
                "source_record_number": row.source_record_number,
                "source_line": row.source_line,
                "schema_configuration_version_id": row.schema_configuration_version_id,
                "target_profile_version_id": row.target_profile_version_id,
                "identities": {
                    name: result._mapping[name]
                    for name in (
                        "gene_id", "ensembl_gene", "variant_id",
                        "variant_identifier", "variant_namespace",
                    )
                },
                "values": values,
            })

        return {
            "collection_id": collection_id,
            "analysis_run_id": analysis_run_id,
            "target_kind": "burden_binning",
            **filters,
            "total": int(total or 0),
            "limit": limit,
            "offset": offset,
            "records": records,
        }


    def get_ldsc_correlation_page(
        self, principal, *, collection_id, analysis_run_id,
        phenotype=None, other_phenotype=None, ancestry=None, project=None,
        limit=20, offset=0,
    ):
        """Read ordered phenotype-pair evidence after source authorization."""
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        if type(offset) is not int or offset < 0:
            raise ValueError("offset must be non-negative")

        filters = {
            "phenotype": phenotype,
            "other_phenotype": other_phenotype,
            "ancestry": ancestry,
            "project": project,
        }
        for name, value in filters.items():
            if value is not None and (
                not isinstance(value, str) or not value.strip()
            ):
                raise ValueError(f"{name} must be non-empty text")

        collection_id = str(UUID(str(collection_id)))
        analysis_run_id = str(UUID(str(analysis_run_id)))
        allowed_jobs = self._authorized_jobs(
            principal, collection_id, analysis_run_id
        )

        source = LdscGeneticCorrelationRecord
        link = models.ScientificLdscCorrelationLink
        first = aliased(models.ScientificPhenotype)
        other = aliased(models.ScientificPhenotype)
        statement = (
            select(
                source,
                first.id.label("phenotype_id"),
                first.identifier.label("phenotype_identifier"),
                other.id.label("other_phenotype_id"),
                other.identifier.label("other_phenotype_identifier"),
            )
            .select_from(link)
            .join(source, source.id == link.source_record_id)
            .join(first, first.id == link.phenotype_id)
            .join(other, other.id == link.other_phenotype_id)
            .where(
                link.collection_id == collection_id,
                link.analysis_run_id == analysis_run_id,
                source.job_id.in_(allowed_jobs),
            )
        )
        for name, value in filters.items():
            if value is not None:
                statement = statement.where(getattr(source, name) == value)

        total = self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        rows = self.session.execute(
            statement.order_by(
                source.job_id, source.source_record_number, source.id
            ).limit(limit).offset(offset)
        ).all()

        records = []
        for result in rows:
            row = result[0]
            values = {}
            for column in source.__table__.columns:
                if column.name in LINEAGE_COLUMNS:
                    continue
                value = getattr(row, column.name)
                values[column.name] = (
                    str(value) if isinstance(value, Decimal) else value
                )
            records.append({
                "source_record_id": row.id,
                "job_id": row.job_id,
                "source_record_number": row.source_record_number,
                "source_line": row.source_line,
                "schema_configuration_version_id": row.schema_configuration_version_id,
                "target_profile_version_id": row.target_profile_version_id,
                "identities": {
                    name: result._mapping[name]
                    for name in (
                        "phenotype_id", "phenotype_identifier",
                        "other_phenotype_id", "other_phenotype_identifier",
                    )
                },
                "values": values,
            })

        return {
            "collection_id": collection_id,
            "analysis_run_id": analysis_run_id,
            "target_kind": "ldsc_genetic_correlation",
            **filters,
            "total": int(total or 0),
            "limit": limit,
            "offset": offset,
            "records": records,
        }


    def get_ldsc_heritability_page(
        self, principal, *, collection_id, analysis_run_id,
        phenotype=None, annotation=None, tissue=None, biosample=None,
        ancestry=None, biosample_missing=None, limit=20, offset=0,
    ):
        """Read source-authorized heritability evidence and context."""
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        if type(offset) is not int or offset < 0:
            raise ValueError("offset must be non-negative")
        if biosample_missing is not None and type(biosample_missing) is not bool:
            raise ValueError("biosample_missing must be boolean")

        filters = {
            "phenotype": phenotype,
            "annotation": annotation,
            "tissue": tissue,
            "biosample": biosample,
            "ancestry": ancestry,
        }
        for name, value in filters.items():
            if value is not None and (
                not isinstance(value, str) or not value.strip()
            ):
                raise ValueError(f"{name} must be non-empty text")

        collection_id = str(UUID(str(collection_id)))
        analysis_run_id = str(UUID(str(analysis_run_id)))
        allowed_jobs = self._authorized_jobs(
            principal, collection_id, analysis_run_id
        )
        source = LdscPartitionedHeritabilityRecord
        link = models.ScientificLdscHeritabilityLink
        identity = models.ScientificPhenotype
        statement = (
            select(
                source,
                identity.id.label("phenotype_id"),
                identity.identifier.label("phenotype_identifier"),
            )
            .select_from(link)
            .join(source, source.id == link.source_record_id)
            .join(identity, identity.id == link.phenotype_id)
            .where(
                link.collection_id == collection_id,
                link.analysis_run_id == analysis_run_id,
                source.job_id.in_(allowed_jobs),
            )
        )
        for name, value in filters.items():
            if value is not None:
                statement = statement.where(getattr(source, name) == value)
        if biosample_missing is True:
            statement = statement.where(source.biosample.is_(None))
        elif biosample_missing is False:
            statement = statement.where(source.biosample.is_not(None))

        total = self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        rows = self.session.execute(
            statement.order_by(
                source.job_id, source.source_record_number, source.id
            ).limit(limit).offset(offset)
        ).all()

        records = []
        for result in rows:
            row = result[0]
            values = {}
            for column in source.__table__.columns:
                if column.name in LINEAGE_COLUMNS:
                    continue
                value = getattr(row, column.name)
                values[column.name] = (
                    str(value) if isinstance(value, Decimal) else value
                )
            records.append({
                "source_record_id": row.id,
                "job_id": row.job_id,
                "source_record_number": row.source_record_number,
                "source_line": row.source_line,
                "schema_configuration_version_id": row.schema_configuration_version_id,
                "target_profile_version_id": row.target_profile_version_id,
                "identities": {
                    "phenotype_id": result._mapping["phenotype_id"],
                    "phenotype_identifier": result._mapping["phenotype_identifier"],
                },
                "values": values,
            })

        return {
            "collection_id": collection_id,
            "analysis_run_id": analysis_run_id,
            "target_kind": "ldsc_partitioned_heritability",
            **filters,
            "biosample_missing": biosample_missing,
            "total": int(total or 0),
            "limit": limit,
            "offset": offset,
            "records": records,
        }


    def get_meta_analysis_page(
        self, principal, *, collection_id, analysis_run_id, target_kind,
        variant_id=None, phenotype=None, ancestry=None,
        meta_type_context=None, lead_snp=None, clump_label=None,
        limit=20, offset=0,
    ):
        """Read authorized meta-analysis evidence with SQL pagination."""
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
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        if type(offset) is not int or offset < 0:
            raise ValueError("offset must be non-negative")

        filters = {
            "variant_id": variant_id,
            "phenotype": phenotype,
            "ancestry": ancestry,
            "meta_type_context": meta_type_context,
        }
        for name, value in filters.items():
            if value is not None and (
                not isinstance(value, str) or not value.strip()
            ):
                raise ValueError(f"{name} must be non-empty text")
        if lead_snp is not None and type(lead_snp) is not bool:
            raise ValueError("lead_snp must be boolean")
        if clump_label is not None and (
            type(clump_label) is not int
            or not -(2**63) <= clump_label < 2**63
        ):
            raise ValueError("clump_label must be a signed 64-bit integer")
        if target_kind == "meta_analysis_specific" and (
            lead_snp is not None or clump_label is not None
        ):
            raise ValueError("Clump filters require meta_analysis_clumped")

        collection_id = str(UUID(str(collection_id)))
        analysis_run_id = str(UUID(str(analysis_run_id)))
        allowed_jobs = self._authorized_jobs(
            principal, collection_id, analysis_run_id
        )

        source, link = destinations[target_kind]
        variant = models.ScientificVariant
        trait = models.ScientificPhenotype
        statement = (
            select(
                source,
                variant.id.label("variant_id"),
                variant.identifier.label("variant_identifier"),
                variant.namespace.label("variant_namespace"),
                trait.id.label("phenotype_id"),
                trait.identifier.label("phenotype_identifier"),
            )
            .select_from(link)
            .join(source, source.id == link.source_record_id)
            .join(
                variant,
                (variant.id == link.variant_id)
                & (variant.collection_id == link.collection_id),
            )
            .join(
                trait,
                (trait.id == link.phenotype_id)
                & (trait.collection_id == link.collection_id),
            )
            .where(
                link.collection_id == collection_id,
                link.analysis_run_id == analysis_run_id,
                source.job_id.in_(allowed_jobs),
            )
        )
        for name, value in filters.items():
            if value is not None:
                statement = statement.where(getattr(source, name) == value)
        if lead_snp is not None:
            statement = statement.where(source.lead_snp == lead_snp)
        if clump_label is not None:
            statement = statement.where(source.clump_label == clump_label)

        total = self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        rows = self.session.execute(
            statement.order_by(
                source.job_id, source.source_record_number, source.id
            ).limit(limit).offset(offset)
        ).all()

        records = []
        for result in rows:
            row = result[0]
            values = {}
            for column in source.__table__.columns:
                if column.name in LINEAGE_COLUMNS:
                    continue
                value = getattr(row, column.name)
                values[column.name] = (
                    str(value) if isinstance(value, Decimal) else value
                )
            records.append({
                "source_record_id": row.id,
                "job_id": row.job_id,
                "source_record_number": row.source_record_number,
                "source_line": row.source_line,
                "schema_configuration_version_id": (
                    row.schema_configuration_version_id
                ),
                "target_profile_version_id": row.target_profile_version_id,
                "identities": {
                    name: result._mapping[name]
                    for name in (
                        "variant_id", "variant_identifier",
                        "variant_namespace", "phenotype_id",
                        "phenotype_identifier",
                    )
                },
                "values": values,
            })

        return {
            "collection_id": collection_id,
            "analysis_run_id": analysis_run_id,
            "target_kind": target_kind,
            **filters,
            "lead_snp": lead_snp,
            "clump_label": clump_label,
            "total": int(total or 0),
            "limit": limit,
            "offset": offset,
            "records": records,
        }


    def get_huge_page(
        self, principal, *, collection_id, analysis_run_id, target_kind,
        ensembl_id=None, gene_symbol=None, phenotype=None,
        resolution_method=None, causal_variant_id=None,
        limit=20, offset=0,
    ):
        """Read HuGE evidence after authorizing every registered source job."""
        destinations = {
            "huge_common": (HugeCommonRecord, models.ScientificHugeCommonLink),
            "huge_rare": (HugeRareRecord, models.ScientificHugeRareLink),
        }
        if not isinstance(target_kind, str) or target_kind not in destinations:
            raise ValueError("Unsupported HuGE target kind")
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        if type(offset) is not int or offset < 0:
            raise ValueError("offset must be non-negative")
        filters = {
            "ensembl_id": ensembl_id,
            "gene_symbol": gene_symbol,
            "phenotype": phenotype,
            "causal_variant_id": causal_variant_id,
        }
        for name, value in filters.items():
            if value is not None and (
                not isinstance(value, str) or not value.strip()
            ):
                raise ValueError(f"{name} must be non-empty text")
        if resolution_method is not None and resolution_method not in (
            "gene_mapping", "unresolved",
        ):
            raise ValueError("Unsupported resolution method")
        if target_kind == "huge_common" and resolution_method is not None:
            raise ValueError("Resolution filtering requires huge_rare")
        if target_kind == "huge_rare" and causal_variant_id is not None:
            raise ValueError("Causal variant filtering requires huge_common")

        collection_id = str(UUID(str(collection_id)))
        analysis_run_id = str(UUID(str(analysis_run_id)))
        allowed_jobs = self._authorized_jobs(
            principal, collection_id, analysis_run_id
        )
        source, link = destinations[target_kind]
        gene = models.ScientificGene
        trait = models.ScientificPhenotype
        statement = (
            select(
                source, link,
                gene.accession.label("ensembl_identifier"),
                trait.identifier.label("phenotype_identifier"),
            )
            .select_from(link)
            .join(source, source.id == link.source_record_id)
            .outerjoin(
                gene,
                (gene.id == link.gene_id)
                & (gene.collection_id == link.collection_id),
            )
            .join(
                trait,
                (trait.id == link.phenotype_id)
                & (trait.collection_id == link.collection_id),
            )
            .where(
                link.collection_id == collection_id,
                link.analysis_run_id == analysis_run_id,
                source.job_id.in_(allowed_jobs),
            )
        )
        if ensembl_id is not None:
            statement = statement.where(
                gene.namespace == "ensembl_gene",
                gene.accession == ensembl_id,
            )
        for name in ("gene_symbol", "phenotype"):
            value = filters[name]
            if value is not None:
                statement = statement.where(getattr(source, name) == value)
        if resolution_method is not None:
            statement = statement.where(
                link.resolution_method == resolution_method
            )
        if causal_variant_id is not None:
            statement = statement.where(
                source.causal_variant_id == causal_variant_id
            )

        total = self.session.scalar(
            select(func.count()).select_from(statement.subquery())
        )
        rows = self.session.execute(
            statement.order_by(
                source.job_id, source.source_record_number, source.id
            ).limit(limit).offset(offset)
        ).all()
        records = []
        for result in rows:
            row, evidence = result[0], result[1]
            values = {}
            for column in source.__table__.columns:
                if column.name in LINEAGE_COLUMNS:
                    continue
                value = getattr(row, column.name)
                values[column.name] = (
                    str(value) if isinstance(value, Decimal) else value
                )
            identities = {
                "gene_id": evidence.gene_id,
                "ensembl_identifier": result.ensembl_identifier,
                "phenotype_id": evidence.phenotype_id,
                "phenotype_identifier": result.phenotype_identifier,
            }
            record = {
                "source_record_id": row.id,
                "job_id": row.job_id,
                "source_record_number": row.source_record_number,
                "source_line": row.source_line,
                "schema_configuration_version_id": (
                    row.schema_configuration_version_id
                ),
                "target_profile_version_id": row.target_profile_version_id,
                "identities": identities,
                "values": values,
            }
            if target_kind == "huge_common":
                identities["variant_id"] = evidence.variant_id
                identities["variant_identifier"] = row.causal_variant_id
            else:
                record.update({
                    "gene_mapping_link_id": evidence.gene_mapping_link_id,
                    "resolution_method": evidence.resolution_method,
                    "resolution_note": evidence.resolution_note,
                })
            records.append(record)

        return {
            "collection_id": collection_id,
            "analysis_run_id": analysis_run_id,
            "target_kind": target_kind,
            **filters,
            "resolution_method": resolution_method,
            "total": int(total or 0),
            "limit": limit,
            "offset": offset,
            "records": records,
        }
