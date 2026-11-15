"""Stream raw Results CSV into typed SQL batches and checkpoints."""

import csv
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.database_models import IngestionJob, JobCheckpoint
from app.services.results_csv_mapper import (
    CLUSTER_TRAIT_NUMERIC_FIELDS,
    GENE_SUMMARY_NUMERIC_FIELDS,
    REQUIRED_HEADERS,
    map_cluster_trait,
    map_gene_summary,
    map_raw_result,
)
from app.services.scientific_batch_service import stage_scientific_batch
from app.services.skipped_record_service import SkippedBatchRecord
from app.services.target_profile_repository import TargetProfileRepository
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)


def process_raw_results_csv(
    session: Session,
    *,
    job_id: str,
    source_path: Path,
    gene_symbol: str,
    chromosome: str | None,
    batch_size: int = 1000,
) -> dict:
    """Commit typed batches; the caller owns job status and result exports.

    The worker must hold its existing per-job lock. The source must be the
    immutable stored upload associated with this job.
    """
    if type(batch_size) is not int or not 1 <= batch_size <= 10000:
        raise ValueError("batch_size must be between 1 and 10000")
    if chromosome is not None and not isinstance(chromosome, str):
        raise ValueError("Chromosome context must be text or None")

    job = session.get(IngestionJob, job_id)
    if job is None:
        raise ValueError("Ingestion job not found")
    if job.status not in {"queued", "processing", "running"}:
        raise ValueError("Job must be queued or processing")
    if job.schema_configuration_version_id is None:
        raise ValueError("Typed ingestion requires a pinned schema version")

    version = TargetProfileRepository(session).get_job_version(job_id)
    if (
        version.target_kind not in {
            "cluster_variant_trait", "gene_summary", "cluster_trait"
        }
        or version.source_format.upper() != "CSV"
    ):
        raise ValueError("Unsupported target profile for raw Results CSV")

    if version.target_kind == "cluster_variant_trait":
        if not isinstance(gene_symbol, str) or not gene_symbol.strip():
            raise ValueError("Explicit gene context is required")
        expected_headers = REQUIRED_HEADERS
        summary_mapper = None
    elif version.target_kind == "gene_summary":
        expected_headers = {
            "genes", "cluster", "Trait", *GENE_SUMMARY_NUMERIC_FIELDS
        }
        summary_mapper = map_gene_summary
    else:
        expected_headers = {
            "genes", "cluster", "Trait", *CLUSTER_TRAIT_NUMERIC_FIELDS
        }
        summary_mapper = map_cluster_trait

    schema_id = job.schema_configuration_version_id
    profile_id = version.id
    checkpoint = session.scalar(
        select(JobCheckpoint)
        .where(JobCheckpoint.job_id == job_id)
        .order_by(JobCheckpoint.batch_number.desc())
        .limit(1)
    )
    resume_index = checkpoint.last_record_index if checkpoint else 0
    batch_number = checkpoint.batch_number + 1 if checkpoint else 1

    accepted = []
    rejected = []
    skipped = []
    pending = 0
    last_index = 0
    last_line = None

    def flush_batch():
        nonlocal batch_number, pending
        try:
            stage_scientific_batch(
                session,
                job_id=job_id,
                batch_number=batch_number,
                schema_configuration_version_id=schema_id,
                target_profile_version_id=profile_id,
                last_record_index=last_index,
                last_source_line=last_line,
                accepted_records=accepted,
                rejected_records=rejected,
                skipped_records=skipped,
            )
            session.commit()
        except Exception:
            session.rollback()
            raise

        batch_number += 1
        accepted.clear()
        rejected.clear()
        skipped.clear()
        pending = 0

    with Path(source_path).open(
        encoding="utf-8-sig", newline=""
    ) as stream:
        reader = csv.DictReader(stream, strict=True)
        headers = reader.fieldnames
        if (
            headers is None
            or len(headers) != len(set(headers))
            or not expected_headers.issubset(headers)
            or (summary_mapper is not None and set(headers) != expected_headers)
        ):
            raise ValueError("Missing or duplicate raw Results CSV headers")

        for last_index, row in enumerate(reader, start=1):
            last_line = reader.line_num
            if None in row or any(value is None for value in row.values()):
                raise ValueError(
                    f"CSV column count mismatch at source record {last_index}"
                )
            if last_index <= resume_index:
                continue

            if summary_mapper is None:
                result = map_raw_result(
                    row,
                    gene_symbol=gene_symbol,
                    chromosome=chromosome,
                    source_record_number=last_index,
                    source_line=last_line,
                )
            else:
                result = summary_mapper(
                    row,
                    source_record_number=last_index,
                    source_line=last_line,
                )
            if isinstance(result, TypedBatchRecord):
                accepted.append(result)
            elif isinstance(result, RejectedBatchRecord):
                rejected.append(result)
            elif isinstance(result, SkippedBatchRecord):
                skipped.append(result)
            else:
                raise TypeError("Unexpected mapper result")

            pending += 1
            if pending == batch_size:
                flush_batch()

        if last_index < resume_index:
            raise ValueError("Source file ends before the saved checkpoint")
        if pending:
            flush_batch()

    session.refresh(job)
    if job.processed_records != last_index:
        raise ValueError("Persisted count does not match source record count")
    if job.processed_records != (
        job.accepted_records + job.rejected_records + job.skipped_records
    ):
        raise ValueError("Persisted scientific counts do not reconcile")

    return {
        "processed_records": job.processed_records,
        "accepted_records": job.accepted_records,
        "rejected_records": job.rejected_records,
        "skipped_records": job.skipped_records,
        "error_count": job.error_count,
    }
