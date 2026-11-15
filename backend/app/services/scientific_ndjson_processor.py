"""Stream scientific NDJSON into typed SQL batches and checkpoints."""

from pathlib import Path

from sqlalchemy import select

from app.models.database_models import IngestionJob, JobCheckpoint
from app.services.burden_binning_mapper import map_burden_record
from app.services.huge_ndjson_mapper import HUGE_FIELD_MAPS, map_huge_record
from app.services.meta_analysis_mapper import META_KINDS, map_meta_analysis_line
from app.services.scientific_batch_service import stage_scientific_batch
from app.services.scientific_ndjson_decoder import (
    decode_scientific_object,
)
from app.services.target_profile_repository import TargetProfileRepository
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)


def process_scientific_ndjson(
    session,
    *,
    job_id: str,
    source_path: Path,
    batch_size: int = 1000,
) -> dict:
    """Commit typed batches; caller owns the worker lock and job lifecycle."""
    if type(batch_size) is not int or not 1 <= batch_size <= 10000:
        raise ValueError("batch_size must be between 1 and 10000")

    job = session.get(IngestionJob, job_id)
    if job is None:
        raise ValueError("Ingestion job not found")
    if job.status not in {"queued", "processing", "running"}:
        raise ValueError("Job must be queued or processing")
    if job.schema_configuration_version_id is None:
        raise ValueError("Typed ingestion requires a pinned schema version")

    version = TargetProfileRepository(session).get_job_version(job_id)
    if (
        version.target_kind not in {*HUGE_FIELD_MAPS, *META_KINDS, "burden_binning"}
        or version.source_format.upper() != "NDJSON"
    ):
        raise ValueError("Unsupported scientific NDJSON profile")

    schema_id = job.schema_configuration_version_id
    profile_id = version.id
    target_kind = version.target_kind

    context = version.extraction_config
    if target_kind in META_KINDS:
        if not isinstance(context, dict):
            raise ValueError("Meta-analysis profile requires explicit context")
        for field in ("ancestry", "meta_type_context"):
            value = context.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"Explicit {field} context is required")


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
            stage_scientific_batch(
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
            session.commit()
        except Exception:
            session.rollback()
            raise
        accepted.clear()
        rejected.clear()
        pending = 0
        batch_number += 1

    with Path(source_path).open(encoding="utf-8-sig") as stream:
        for source_line, line in enumerate(stream, 1):
            if not line.strip():
                continue
            record_number += 1
            if record_number <= resume_index:
                continue

            try:
                record = decode_scientific_object(line)
            except (ValueError, TypeError):
                result = RejectedBatchRecord(
                    source_record_number=record_number,
                    source_line=source_line,
                    record_data={"raw_line": line.rstrip("\r\n")},
                    errors=[{
                        "reason_code": "INVALID_JSON_OBJECT",
                        "field_path": None,
                        "message": (
                            "Expected one valid JSON object with unique keys per line"
                        ),
                    }],
                )
            else:
                if target_kind in META_KINDS:
                    result = map_meta_analysis_line(
                        line,
                        target_kind=target_kind,
                        ancestry=context["ancestry"],
                        meta_type_context=context["meta_type_context"],
                        source_record_number=record_number,
                        source_line=source_line,
                    )
                elif target_kind == "burden_binning":
                    result = map_burden_record(
                        record,
                        source_record_number=record_number,
                        source_line=source_line,
                        raw_line=line,
                    )
                else:
                    result = map_huge_record(
                        record,
                        target_kind=target_kind,
                        source_record_number=record_number,
                        source_line=source_line,
                    )

            if isinstance(result, TypedBatchRecord):
                accepted.append(result)
            elif isinstance(result, RejectedBatchRecord):
                rejected.append(result)
            else:
                raise TypeError("Unexpected NDJSON mapper result")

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
