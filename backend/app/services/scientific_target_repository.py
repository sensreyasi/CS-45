"""Stage typed scientific rows in the caller's transaction."""

from collections.abc import Sequence
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Numeric, select
from sqlalchemy.orm import Session

from app.models.database_models import (
    BurdenBinningRecord,
    ClusterTraitRecord,
    ClusterVariantTraitRecord,
    GeneAnnotationRecord,
    GeneIdentifierMappingRecord,
    GeneSummaryRecord,
    GwasSummaryRecord,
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
from app.services.rejection_service import (
    stage_structured_rejection,
)
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)

TARGET_MODELS = {
    "meta_analysis_specific": MetaAnalysisSpecificRecord,
    "meta_analysis_clumped": MetaAnalysisClumpedRecord,
    "ldsc_partitioned_heritability": LdscPartitionedHeritabilityRecord,
    "ldsc_genetic_correlation": LdscGeneticCorrelationRecord,
    "burden_binning": BurdenBinningRecord,
    "wes": WesGeneRecord,
    "nearest_genes": NearestGeneRecord,
    "gene_annotations": GeneAnnotationRecord,
    "gene_summary": GeneSummaryRecord,
    "cluster_trait": ClusterTraitRecord,
    "cluster_variant_trait": ClusterVariantTraitRecord,
    "huge_common": HugeCommonRecord,
    "gene_identifier_mapping": GeneIdentifierMappingRecord,
    "huge_rare": HugeRareRecord,
    "gwas_summary": GwasSummaryRecord,
}

LINEAGE_COLUMNS = {
    "id",
    "job_id",
    "schema_configuration_version_id",
    "target_profile_version_id",
    "source_record_number",
    "source_line",
    "batch_number",
    "created_at",
}


class ScientificTargetIntegrityError(ValueError):
    """Typed data does not match the pinned job configuration."""


class ScientificTargetRepository:
    """Stage typed rows without committing or advancing checkpoints."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def stage_typed_records(
        self,
        *,
        job_id: UUID,
        batch_number: int,
        schema_configuration_version_id: UUID,
        target_profile_version_id: UUID,
        records: Sequence[TypedBatchRecord],
    ) -> int:
        if type(batch_number) is not int or batch_number < 1:
            raise ValueError("batch_number must be positive")

        if not records:
            return 0

        job_key = str(UUID(str(job_id)))
        schema_key = str(UUID(str(schema_configuration_version_id)))
        profile_key = str(UUID(str(target_profile_version_id)))

        job = self.session.scalar(
            select(IngestionJob)
            .where(IngestionJob.job_id == job_key)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if job is None:
            raise ScientificTargetIntegrityError("Job is unavailable")

        if (
            job.schema_configuration_version_id != schema_key
            or job.target_profile_version_id != profile_key
        ):
            raise ScientificTargetIntegrityError(
                "Batch versions do not match the pinned job versions"
            )

        version = self.session.get(
            TargetProfileVersionModel,
            profile_key,
        )
        if version is None:
            raise ScientificTargetIntegrityError(
                "Pinned target version is unavailable"
            )

        model = TARGET_MODELS.get(version.target_kind)
        if model is None:
            raise ScientificTargetIntegrityError(
                "Unsupported scientific target kind"
            )

        columns = model.__table__.columns
        value_columns = {
            column.name: column
            for column in columns
            if column.name not in LINEAGE_COLUMNS
        }

        staged = []
        record_numbers = set()

        for record in records:
            if record.source_record_number in record_numbers:
                raise ScientificTargetIntegrityError(
                    "Repeated source record number within batch"
                )
            record_numbers.add(record.source_record_number)

            values = dict(record.values)
            unknown = set(values) - set(value_columns)
            if unknown:
                raise ScientificTargetIntegrityError(
                    "Record contains unsupported target fields"
                )

            for name, column in value_columns.items():
                value = values.get(name)

                if value is None:
                    if not column.nullable:
                        raise ScientificTargetIntegrityError(
                            f"Required target field is missing: {name}"
                        )
                    continue

                if isinstance(column.type, Numeric):
                    if isinstance(value, bool) or not isinstance(
                        value, (Decimal, int)
                    ):
                        raise ScientificTargetIntegrityError(
                            f"{name} requires Decimal or integer input"
                        )
                    if (
                        isinstance(value, Decimal)
                        and not value.is_finite()
                    ):
                        raise ScientificTargetIntegrityError(
                            f"{name} requires a finite decimal"
                        )

            staged.append(
                model(
                    job_id=job_key,
                    schema_configuration_version_id=schema_key,
                    target_profile_version_id=profile_key,
                    source_record_number=record.source_record_number,
                    source_line=record.source_line,
                    batch_number=batch_number,
                    **values,
                )
            )

        self.session.add_all(staged)
        self.session.flush()
        return len(staged)


    def stage_rejected_records(
        self,
        *,
        job_id: UUID,
        batch_number: int,
        schema_configuration_version_id: UUID,
        target_profile_version_id: UUID,
        records: Sequence[RejectedBatchRecord],
    ) -> int:
        """Stage rejections under the exact pinned job versions."""
        if type(batch_number) is not int or batch_number < 1:
            raise ValueError("batch_number must be positive")
        if not records:
            return 0

        job_key = str(UUID(str(job_id)))
        schema_key = str(UUID(str(schema_configuration_version_id)))
        profile_key = str(UUID(str(target_profile_version_id)))

        job = self.session.scalar(
            select(IngestionJob)
            .where(IngestionJob.job_id == job_key)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if job is None:
            raise ScientificTargetIntegrityError("Job is unavailable")

        if (
            job.schema_configuration_version_id != schema_key
            or job.target_profile_version_id != profile_key
        ):
            raise ScientificTargetIntegrityError(
                "Batch versions do not match the pinned job versions"
            )

        version = self.session.get(
            TargetProfileVersionModel,
            profile_key,
        )
        if version is None:
            raise ScientificTargetIntegrityError(
                "Pinned target version is unavailable"
            )

        model = TARGET_MODELS.get(version.target_kind)
        if model is None:
            raise ScientificTargetIntegrityError(
                "Unsupported scientific target kind"
            )

        seen = set()
        for record in records:
            number = record.source_record_number
            if number in seen:
                raise ScientificTargetIntegrityError(
                    "Repeated rejected record number within batch"
                )
            seen.add(number)

            accepted_id = self.session.scalar(
                select(model.id).where(
                    model.job_id == job_key,
                    model.source_record_number == number,
                )
            )
            if accepted_id is not None:
                raise ScientificTargetIntegrityError(
                    "Source record already has accepted typed output"
                )

            stage_structured_rejection(
                database_session=self.session,
                job_id=job_key,
                row_number=number,
                record_data=dict(record.record_data),
                validation_errors=[
                    dict(error) for error in record.errors
                ],
                source_line=record.source_line,
                batch_number=batch_number,
            )

        self.session.flush()
        return len(records)
