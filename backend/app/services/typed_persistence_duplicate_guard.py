"""Week 10 duplicate protection for typed-record persistence."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from uuid import UUID

from app.services.typed_batch_writer_contract import TypedBatchRecord
from app.services.typed_persistence_idempotency import (
    TypedRecordIdempotencyKey,
    build_typed_record_idempotency_key,
)


@dataclass(frozen=True, slots=True)
class TypedRecordDuplicateSelection:
    """Separate new typed records from idempotent duplicates."""

    records_to_insert: tuple[TypedBatchRecord, ...]
    duplicate_keys: tuple[TypedRecordIdempotencyKey, ...]

    @property
    def insert_count(self) -> int:
        return len(self.records_to_insert)

    @property
    def duplicate_count(self) -> int:
        return len(self.duplicate_keys)


def select_idempotent_typed_records(
    *,
    job_id: UUID | str,
    schema_configuration_version_id: UUID | str,
    target_profile_version_id: UUID | str,
    records: Sequence[TypedBatchRecord],
    existing_keys: Collection[
        TypedRecordIdempotencyKey
    ] = (),
) -> TypedRecordDuplicateSelection:
    """
    Return only typed records that have not already been persisted.

    Duplicate protection applies both to records already persisted by a
    previous attempt and duplicate records repeated inside the same batch.
    """

    seen_keys = set(existing_keys)
    records_to_insert: list[TypedBatchRecord] = []
    duplicate_keys: list[
        TypedRecordIdempotencyKey
    ] = []

    for record in records:
        key = build_typed_record_idempotency_key(
            job_id=job_id,
            source_record_number=(
                record.source_record_number
            ),
            schema_configuration_version_id=(
                schema_configuration_version_id
            ),
            target_profile_version_id=(
                target_profile_version_id
            ),
        )

        if key in seen_keys:
            duplicate_keys.append(key)
            continue

        seen_keys.add(key)
        records_to_insert.append(record)

    return TypedRecordDuplicateSelection(
        records_to_insert=tuple(records_to_insert),
        duplicate_keys=tuple(duplicate_keys),
    )
