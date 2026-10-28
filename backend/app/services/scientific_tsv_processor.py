"""Stream GWAS TSV records into typed SQL batches and checkpoints."""

import csv
from pathlib import Path

from sqlalchemy import select

from app.models.database_models import IngestionJob, JobCheckpoint
from app.services.gwas_tsv_mapper import GWAS_HEADERS, map_gwas_record
from app.services.scientific_batch_service import stage_scientific_batch
from app.services.target_profile_repository import TargetProfileRepository
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)


def process_scientific_tsv(
    session,
    *,
    job_id: str,
    source_path: Path,
    batch_size: int = 1000,
    progress_callback=None,
) -> dict:
    """Commit bounded batches; caller owns the worker lock and lifecycle.

    Progress callbacks run only after the batch transaction commits.
    Resume uses source-record position, independent of batch size.
    """
    if type(batch_size) is not int or not 1 <= batch_size <= 10000:
        raise ValueError("batch_size must be between 1 and 10000")
    if progress_callback is not None and not callable(progress_callback):
        raise TypeError("progress_callback must be callable")

    job = session.get(IngestionJob, job_id)
    if job is None:
        raise ValueError("Ingestion job not found")
    if job.status not in {"queued", "processing", "running"}:
        raise ValueError("Job must be queued or processing")
    if job.schema_configuration_version_id is None:
        raise ValueError("Typed ingestion requires a pinned schema version")

    version = TargetProfileRepository(session).get_job_version(job_id)
    if (
        version.target_kind != "gwas_summary"
        or version.source_format.upper() != "TSV"
    ):
        raise ValueError("Unsupported scientific TSV profile")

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
    pending = 0
    record_number = 0
    source_line = None

    def flush_batch():
        nonlocal pending, batch_number
        try:
            checkpoint = stage_scientific_batch(
                session,
                job_id=job_id,
                batch_number=batch_number,
                schema_configuration_version_id=schema_id,
                target_profile_version_id=profile_id,
                last_record_index=record_number,
                last_source_line=source_line,
                accepted_records=accepted,
                rejected_records=rejected,
                skipped_records=[],
            )
            progress = {
                "batch_number": batch_number,
                "processed_records": checkpoint.processed_records,
                "accepted_records": checkpoint.accepted_records,
                "rejected_records": checkpoint.rejected_records,
            }
            session.commit()
        except Exception:
            session.rollback()
            raise

        accepted.clear()
        rejected.clear()
        pending = 0
        batch_number += 1
        if progress_callback is not None:
            progress_callback(progress)

    with Path(source_path).open(
        encoding="utf-8-sig", newline=""
    ) as stream:
        reader = csv.DictReader(stream, delimiter="\t", strict=True)
        headers = reader.fieldnames
        if (
            headers is None
            or len(headers) != len(set(headers))
            or set(headers) != GWAS_HEADERS
        ):
            raise ValueError("Missing, duplicate or unexpected GWAS TSV headers")

        for record_number, row in enumerate(reader, 1):
            source_line = reader.line_num
            if None in row or any(value is None for value in row.values()):
                raise ValueError(
                    f"TSV column count mismatch at source record {record_number}"
                )
            if record_number <= resume_index:
                continue

            result = map_gwas_record(
                row,
                source_record_number=record_number,
                source_line=source_line,
            )
            if isinstance(result, TypedBatchRecord):
                accepted.append(result)
            elif isinstance(result, RejectedBatchRecord):
                rejected.append(result)
            else:
                raise TypeError("Unexpected GWAS mapper result")

            pending += 1
            if pending == batch_size:
                flush_batch()

        if record_number < resume_index:
            raise ValueError("Source file ends before the saved checkpoint")
        if pending:
            flush_batch()

    session.refresh(job)
    if job.processed_records != record_number:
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
