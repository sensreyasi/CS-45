"""Bounded typed-result exports for the ingestion worker."""

from decimal import Decimal

from sqlalchemy import select

from app.models.database_models import IngestionJob, WesMaskRecord
from app.services.result_storage_service import append_result_batch
from app.services.scientific_target_repository import (
    LINEAGE_COLUMNS,
    TARGET_MODELS,
)
from app.services.target_profile_repository import TargetProfileRepository


def write_typed_accepted_results(
    session, job_id, accepted_output, rejected_output, *, batch_size=1000,
):
    """Export committed typed rows; caller must hold the worker job lock."""
    if type(batch_size) is not int or batch_size < 1:
        raise ValueError("batch_size must be positive")

    job = session.get(IngestionJob, job_id)
    if job is None:
        raise ValueError("Ingestion job not found")
    version = TargetProfileRepository(session).get_job_version(job_id)
    model = TARGET_MODELS.get(version.target_kind)
    if model is None:
        raise ValueError("Unsupported typed result target")

    last_record = 0
    written = 0
    while True:
        rows = session.scalars(
            select(model)
            .where(
                model.job_id == job_id,
                model.schema_configuration_version_id
                == job.schema_configuration_version_id,
                model.target_profile_version_id == version.id,
                model.source_record_number > last_record,
            )
            .order_by(model.source_record_number)
            .limit(batch_size)
        ).all()
        if not rows:
            break

        masks_by_parent = {}
        if version.target_kind == "wes":
            parent_ids = [row.id for row in rows]
            masks = session.scalars(
                select(WesMaskRecord)
                .where(WesMaskRecord.parent_id.in_(parent_ids))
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
        for row in rows:
            values = {}
            for column in model.__table__.columns:
                if column.name in LINEAGE_COLUMNS:
                    continue
                value = getattr(row, column.name)
                values[column.name] = (
                    str(value) if isinstance(value, Decimal) else value
                )
            if version.target_kind == "wes":
                values["masks"] = masks_by_parent.get(row.id, [])
            records.append({
                "record_index": row.source_record_number,
                "source_line": row.source_line,
                "schema_configuration_version_id": (
                    row.schema_configuration_version_id
                ),
                "target_profile_version_id": row.target_profile_version_id,
                "record_data": values,
            })

        append_result_batch(
            accepted_output=accepted_output,
            rejected_output=rejected_output,
            accepted_records=records,
            rejected_records=[],
        )
        written += len(rows)
        last_record = rows[-1].source_record_number

    if written != job.accepted_records:
        raise ValueError("Typed export count does not match accepted count")
    return written
