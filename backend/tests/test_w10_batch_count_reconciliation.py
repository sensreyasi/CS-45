"""Tests for Week 10 typed batch-count reconciliation."""

import pytest

from app.services.batch_count_reconciliation import (
    BatchCountReconciliationError,
    BatchCountSummary,
    reconcile_batch_counts,
)


def test_reconciled_counts_are_returned():
    summary = reconcile_batch_counts(
        processed_records=3,
        accepted_records=2,
        rejected_records=1,
        typed_inserted_records=2,
    )

    assert summary == BatchCountSummary(
        processed_records=3,
        accepted_records=2,
        rejected_records=1,
        typed_inserted_records=2,
    )


def test_accepted_only_batch_reconciles():
    summary = reconcile_batch_counts(
        processed_records=2,
        accepted_records=2,
        rejected_records=0,
        typed_inserted_records=2,
    )

    assert summary.processed_records == 2
    assert summary.typed_inserted_records == 2


def test_rejected_only_batch_reconciles():
    summary = reconcile_batch_counts(
        processed_records=2,
        accepted_records=0,
        rejected_records=2,
        typed_inserted_records=0,
    )

    assert summary.processed_records == 2
    assert summary.typed_inserted_records == 0


def test_processed_count_mismatch_is_rejected():
    with pytest.raises(
        BatchCountReconciliationError,
        match=(
            "processed_records must equal "
            "accepted_records \\+ rejected_records"
        ),
    ):
        reconcile_batch_counts(
            processed_records=4,
            accepted_records=2,
            rejected_records=1,
            typed_inserted_records=2,
        )


def test_typed_inserted_count_mismatch_is_rejected():
    with pytest.raises(
        BatchCountReconciliationError,
        match=(
            "typed_inserted_records must equal "
            "accepted_records"
        ),
    ):
        reconcile_batch_counts(
            processed_records=3,
            accepted_records=2,
            rejected_records=1,
            typed_inserted_records=1,
        )


@pytest.mark.parametrize(
    (
        "field_name",
        "values",
    ),
    [
        (
            "processed_records",
            {
                "processed_records": -1,
                "accepted_records": 0,
                "rejected_records": 0,
                "typed_inserted_records": 0,
            },
        ),
        (
            "accepted_records",
            {
                "processed_records": 0,
                "accepted_records": True,
                "rejected_records": 0,
                "typed_inserted_records": 0,
            },
        ),
        (
            "rejected_records",
            {
                "processed_records": 0,
                "accepted_records": 0,
                "rejected_records": -1,
                "typed_inserted_records": 0,
            },
        ),
        (
            "typed_inserted_records",
            {
                "processed_records": 0,
                "accepted_records": 0,
                "rejected_records": 0,
                "typed_inserted_records": True,
            },
        ),
    ],
)
def test_counts_must_be_non_negative_integers(
    field_name,
    values,
):
    with pytest.raises(
        BatchCountReconciliationError,
        match=(
            f"{field_name} must be a "
            "non-negative integer"
        ),
    ):
        reconcile_batch_counts(
            **values
        )
