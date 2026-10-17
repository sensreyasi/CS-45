"""Week 10 typed-record idempotency identity."""

from dataclasses import dataclass
from uuid import UUID


def _normalise_uuid(
    name: str,
    value: UUID | str,
) -> UUID:
    if isinstance(value, UUID):
        return value

    try:
        return UUID(str(value))
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"{name} must be a valid UUID"
        ) from exc


@dataclass(frozen=True, slots=True)
class TypedRecordIdempotencyKey:
    """Stable identity for one persisted typed source record."""

    job_id: UUID
    source_record_number: int
    schema_configuration_version_id: UUID
    target_profile_version_id: UUID

    def as_tuple(
        self,
    ) -> tuple[UUID, int, UUID, UUID]:
        return (
            self.job_id,
            self.source_record_number,
            self.schema_configuration_version_id,
            self.target_profile_version_id,
        )


def build_typed_record_idempotency_key(
    *,
    job_id: UUID | str,
    source_record_number: int,
    schema_configuration_version_id: UUID | str,
    target_profile_version_id: UUID | str,
) -> TypedRecordIdempotencyKey:
    """
    Build the stable identity used to prevent duplicate typed rows.

    Batch number is intentionally excluded because the same source
    record may be replayed during retry or checkpoint recovery.
    """

    if (
        type(source_record_number) is not int
        or source_record_number < 1
    ):
        raise ValueError(
            "source_record_number must be a positive integer"
        )

    return TypedRecordIdempotencyKey(
        job_id=_normalise_uuid(
            "job_id",
            job_id,
        ),
        source_record_number=source_record_number,
        schema_configuration_version_id=_normalise_uuid(
            "schema_configuration_version_id",
            schema_configuration_version_id,
        ),
        target_profile_version_id=_normalise_uuid(
            "target_profile_version_id",
            target_profile_version_id,
        ),
    )
