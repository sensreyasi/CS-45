"""Week 10 batch-count reconciliation for typed persistence."""

from dataclasses import dataclass


class BatchCountReconciliationError(ValueError):
    """Raised when persisted batch counts do not reconcile."""


def _require_non_negative_integer(
    name: str,
    value: int,
) -> None:
    if (
        type(value) is not int
        or value < 0
    ):
        raise BatchCountReconciliationError(
            f"{name} must be a non-negative integer"
        )


@dataclass(frozen=True, slots=True)
class BatchCountSummary:
    """Validated counts for one completed ingestion batch."""

    processed_records: int
    accepted_records: int
    rejected_records: int
    typed_inserted_records: int

    def __post_init__(self) -> None:
        for name, value in (
            (
                "processed_records",
                self.processed_records,
            ),
            (
                "accepted_records",
                self.accepted_records,
            ),
            (
                "rejected_records",
                self.rejected_records,
            ),
            (
                "typed_inserted_records",
                self.typed_inserted_records,
            ),
        ):
            _require_non_negative_integer(
                name,
                value,
            )

        if (
            self.processed_records
            != (
                self.accepted_records
                + self.rejected_records
            )
        ):
            raise BatchCountReconciliationError(
                "processed_records must equal "
                "accepted_records + rejected_records"
            )

        if (
            self.typed_inserted_records
            != self.accepted_records
        ):
            raise BatchCountReconciliationError(
                "typed_inserted_records must equal "
                "accepted_records"
            )


def reconcile_batch_counts(
    *,
    processed_records: int,
    accepted_records: int,
    rejected_records: int,
    typed_inserted_records: int,
) -> BatchCountSummary:
    """Validate and return one reconciled batch-count summary."""

    return BatchCountSummary(
        processed_records=processed_records,
        accepted_records=accepted_records,
        rejected_records=rejected_records,
        typed_inserted_records=(
            typed_inserted_records
        ),
    )
