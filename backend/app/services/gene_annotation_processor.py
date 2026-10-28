"""Process bounded nested gene-annotation documents into typed batches."""

import json
from pathlib import Path

from sqlalchemy import select

from app.models.database_models import IngestionJob, JobCheckpoint
from app.services.gene_annotation_mapper import map_gene_annotation
from app.services.scientific_batch_service import stage_scientific_batch
from app.services.target_profile_repository import TargetProfileRepository
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)

MAX_ANNOTATION_DOCUMENT_BYTES = 32 * 1024 * 1024


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key")
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError(f"Non-standard JSON numeric constant: {value}")


def load_annotation_document(source_path):
    """Reject oversized or ambiguous documents before staging any rows."""
    with Path(source_path).open("rb") as stream:
        payload = stream.read(MAX_ANNOTATION_DOCUMENT_BYTES + 1)
    if len(payload) > MAX_ANNOTATION_DOCUMENT_BYTES:
        raise ValueError("Gene annotation document exceeds the 32 MiB limit")

    document = json.loads(
        payload.decode("utf-8-sig"),
        object_pairs_hook=_unique_object,
        parse_constant=_invalid_constant,
    )
    if not isinstance(document, dict):
        raise TypeError("Expected a gene annotation document object")
    if set(document) != {"source_base_url", "genes"}:
        raise ValueError("Unexpected gene annotation document fields")
    if (
        not isinstance(document["source_base_url"], str)
        or not document["source_base_url"].strip()
    ):
        raise ValueError("Document requires a source_base_url")
    if not isinstance(document["genes"], dict) or not document["genes"]:
        raise ValueError("Document requires a non-empty genes object")
    return document


def process_gene_annotations(
    session,
    *,
    job_id: str,
    source_path: Path,
    batch_size: int = 1000,
):
    """Commit annotation observations and checkpoints; caller owns lifecycle."""
    if type(batch_size) is not int or not 1 <= batch_size <= 10000:
        raise ValueError("batch_size must be between 1 and 10000")

    job = session.get(IngestionJob, job_id)
    if job is None:
        raise ValueError("Ingestion job not found")
    if job.status not in {"queued", "processing", "running"}:
        raise ValueError("Job must be queued or processing")
    if job.schema_configuration_version_id is None:
        raise ValueError("Annotation ingestion requires a pinned schema version")

    version = TargetProfileRepository(session).get_job_version(job_id)
    if (
        version.target_kind != "gene_annotations"
        or version.source_format.upper() != "JSON"
    ):
        raise ValueError("Unsupported gene annotation profile")

    schema_id = job.schema_configuration_version_id
    profile_id = version.id
    document = load_annotation_document(source_path)
    genes = document["genes"]

    checkpoint = session.scalar(
        select(JobCheckpoint)
        .where(JobCheckpoint.job_id == job_id)
        .order_by(JobCheckpoint.batch_number.desc())
        .limit(1)
    )
    resume_index = checkpoint.last_record_index if checkpoint else 0
    batch_number = checkpoint.batch_number + 1 if checkpoint else 1
    if len(genes) < resume_index:
        raise ValueError("Source document ends before the saved checkpoint")

    accepted = []
    rejected = []
    pending = 0
    record_number = 0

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
                last_source_line=None,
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

    for record_number, (key, record) in enumerate(genes.items(), 1):
        if record_number <= resume_index:
            continue

        result = map_gene_annotation(
            key,
            record,
            source_base_url=document["source_base_url"],
            source_record_number=record_number,
        )
        if isinstance(result, TypedBatchRecord):
            accepted.append(result)
        elif isinstance(result, RejectedBatchRecord):
            rejected.append(result)
        else:
            raise TypeError("Unexpected annotation mapper result")

        pending += 1
        if pending == batch_size:
            flush_batch()

    if pending:
        flush_batch()

    session.refresh(job)
    if job.processed_records != len(genes):
        raise ValueError("Persisted annotation count does not match source")
    if job.processed_records != (
        job.accepted_records + job.rejected_records + job.skipped_records
    ):
        raise ValueError("Persisted annotation counts do not reconcile")

    return {
        "processed_records": job.processed_records,
        "accepted_records": job.accepted_records,
        "rejected_records": job.rejected_records,
        "skipped_records": job.skipped_records,
        "error_count": job.error_count,
    }
