"""Stage WES parents, ordered masks and checkpoints atomically."""

from uuid import UUID

from sqlalchemy import select

from app.models.database_models import WesGeneRecord, WesMaskRecord
from app.services.scientific_batch_service import stage_scientific_batch
from app.services.wes_ndjson_mapper import MappedWesRecord


def stage_wes_batch(
    session,
    *,
    job_id,
    batch_number,
    schema_configuration_version_id,
    target_profile_version_id,
    last_record_index,
    last_source_line,
    accepted_records,
    rejected_records,
):
    """Flush one complete batch without committing the caller's transaction."""
    accepted_records = list(accepted_records)
    rejected_records = list(rejected_records)
    job_key = str(UUID(str(job_id)))

    for record in accepted_records:
        if not isinstance(record, MappedWesRecord):
            raise TypeError("Expected mapped WES parent and masks")
        for index, mask in enumerate(record.masks, 1):
            if mask.get("mask_index") != index:
                raise ValueError("WES mask indexes must preserve array order")

    # A child insertion failure rolls back parents, counters and checkpoint.
    with session.begin_nested():
        checkpoint = stage_scientific_batch(
            session,
            job_id=job_id,
            batch_number=batch_number,
            schema_configuration_version_id=schema_configuration_version_id,
            target_profile_version_id=target_profile_version_id,
            last_record_index=last_record_index,
            last_source_line=last_source_line,
            accepted_records=[
                record.parent for record in accepted_records
            ],
            rejected_records=rejected_records,
            skipped_records=[],
        )

        if accepted_records:
            numbers = [
                record.parent.source_record_number
                for record in accepted_records
            ]
            parents = dict(session.execute(
                select(
                    WesGeneRecord.source_record_number,
                    WesGeneRecord.id,
                ).where(
                    WesGeneRecord.job_id == job_key,
                    WesGeneRecord.source_record_number.in_(numbers),
                )
            ).all())

            if len(parents) != len(accepted_records):
                raise ValueError("Staged WES parents do not match batch")

            children = [
                {
                    "parent_id": parents[record.parent.source_record_number],
                    **mask,
                }
                for record in accepted_records
                for mask in record.masks
            ]
            if children:
                session.execute(WesMaskRecord.__table__.insert(), children)
            session.flush()

    return checkpoint
