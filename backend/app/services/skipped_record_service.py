"""Stage skipped source records inside the batch transaction."""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.database_models import (
    IngestionJob,
    RejectedRecord,
    SkippedSourceRecord,
    TargetProfileVersionModel,
)
from app.services.scientific_target_repository import (
    TARGET_MODELS,
    ScientificTargetIntegrityError,
)


@dataclass(frozen=True)
class SkippedBatchRecord:
    source_record_number: int
    source_line: int | None
    reason_code: str
    message: str

    def __post_init__(self) -> None:
        if (
            type(self.source_record_number) is not int
            or self.source_record_number < 1
        ):
            raise ValueError("source_record_number must be positive")
        if self.source_line is not None and (
            type(self.source_line) is not int
            or self.source_line < 1
        ):
            raise ValueError("source_line must be positive")
        if (
            not isinstance(self.reason_code, str)
            or not self.reason_code.strip()
            or len(self.reason_code) > 100
        ):
            raise ValueError("Invalid skip reason code")
        if not isinstance(self.message, str) or not self.message.strip():
            raise ValueError("Skip message must not be blank")


def stage_skipped_records(
    session: Session,
    *,
    job_id: UUID | str,
    batch_number: int,
    schema_configuration_version_id: UUID | str,
    target_profile_version_id: UUID | str,
    records: Sequence[SkippedBatchRecord],
) -> int:
    """Stage skips without committing or changing job counters."""
    if type(batch_number) is not int or batch_number < 1:
        raise ValueError("batch_number must be positive")
    if not records:
        return 0

    job_key = str(UUID(str(job_id)))
    schema_key = str(UUID(str(schema_configuration_version_id)))
    profile_key = str(UUID(str(target_profile_version_id)))

    job = session.scalar(
        select(IngestionJob)
        .where(IngestionJob.job_id == job_key)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if job is None or (
        job.schema_configuration_version_id != schema_key
        or job.target_profile_version_id != profile_key
    ):
        raise ScientificTargetIntegrityError(
            "Skip versions do not match the pinned job"
        )

    version = session.get(TargetProfileVersionModel, profile_key)
    model = (
        TARGET_MODELS.get(version.target_kind)
        if version is not None
        else None
    )
    if model is None:
        raise ScientificTargetIntegrityError(
            "Unsupported or unavailable target version"
        )

    seen = set()
    for record in records:
        number = record.source_record_number
        if number in seen:
            raise ScientificTargetIntegrityError(
                "Repeated skipped record number within batch"
            )
        seen.add(number)

        accepted = session.scalar(
            select(model.id).where(
                model.job_id == job_key,
                model.source_record_number == number,
            )
        )
        rejected = session.scalar(
            select(RejectedRecord.id).where(
                RejectedRecord.job_id == job_key,
                RejectedRecord.row_number == number,
            )
        )
        if accepted is not None or rejected is not None:
            raise ScientificTargetIntegrityError(
                "Source record is already accepted or rejected"
            )

        existing = session.scalar(
            select(SkippedSourceRecord).where(
                SkippedSourceRecord.job_id == job_key,
                SkippedSourceRecord.source_record_number == number,
            )
        )

        values = {
            "schema_configuration_version_id": schema_key,
            "target_profile_version_id": profile_key,
            "source_line": record.source_line,
            "batch_number": batch_number,
            "reason_code": record.reason_code,
            "message": record.message,
        }

        if existing is not None:
            if any(
                getattr(existing, key) != value
                for key, value in values.items()
            ):
                raise ScientificTargetIntegrityError(
                    "Conflicting replay of skipped record"
                )
            continue

        session.add(
            SkippedSourceRecord(
                job_id=job_key,
                source_record_number=number,
                **values,
            )
        )

    session.flush()

    # Logical staged count, including identical replay.
    # The coordinator must prevent replay from advancing counters twice.
    return len(records)
