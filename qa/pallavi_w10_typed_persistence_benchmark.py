"""Week 10 typed-persistence large-file benchmark for Pallavi.

This benchmark exercises the bounded file-processing pipeline together with
the Week 10 typed batch writer, count reconciliation and transaction layer.

The physical Week 10 PostgreSQL target repository is intentionally replaced
with a transaction-aware counting repository until the final target schema
and repository are integrated.
"""

import csv
import os
import tempfile
import time
import tracemalloc
from collections.abc import Mapping, Sequence
from pathlib import Path
from uuid import UUID

from app.services.file_processor import process_file
from app.services.typed_batch_transaction_service import (
    BatchProgress,
    commit_typed_batch_transaction,
)
from app.services.typed_batch_writer_contract import (
    RejectedBatchRecord,
    TypedBatchRecord,
)
from app.services.typed_batch_writer_service import (
    RepositoryTypedBatchWriter,
)

TARGET_SIZE_MB = int(
    os.getenv(
        "PALLAVI_W10_TARGET_MB",
        "100",
    )
)
BATCH_SIZE = int(
    os.getenv(
        "PALLAVI_W10_BATCH_SIZE",
        "1000",
    )
)
FAIL_BATCH = int(
    os.getenv(
        "PALLAVI_W10_FAIL_BATCH",
        "3",
    )
)
REJECT_EVERY = int(
    os.getenv(
        "PALLAVI_W10_REJECT_EVERY",
        "10000",
    )
)

BENCHMARK_FILE = (
    Path(tempfile.gettempdir())
    / (
        "cs45_pallavi_w10_typed_"
        f"{TARGET_SIZE_MB}mb.tsv"
    )
)

JOB_ID = UUID(
    "11111111-1111-1111-1111-111111111111"
)
SCHEMA_VERSION_ID = UUID(
    "22222222-2222-2222-2222-222222222222"
)
TARGET_PROFILE_VERSION_ID = UUID(
    "33333333-3333-3333-3333-333333333333"
)


def file_size_mb() -> float:
    """Return benchmark fixture size in MiB."""

    return (
        BENCHMARK_FILE.stat().st_size
        / (1024 * 1024)
    )


def create_large_tsv() -> None:
    """Create a deterministic TSV fixture of at least the target size."""

    if (
        BENCHMARK_FILE.exists()
        and file_size_mb() >= TARGET_SIZE_MB
    ):
        print(
            "Reusing benchmark fixture: "
            f"{BENCHMARK_FILE}"
        )
        return

    BENCHMARK_FILE.unlink(
        missing_ok=True
    )

    print(
        "Creating Week 10 TSV fixture "
        f"(target {TARGET_SIZE_MB} MiB)..."
    )

    row_number = 1

    with BENCHMARK_FILE.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as file:
        writer = csv.writer(
            file,
            delimiter="\t",
            lineterminator="\n",
        )

        writer.writerow(
            [
                "variant_id",
                "chromosome",
                "position",
                "p_value",
            ]
        )

        while True:
            writer.writerow(
                [
                    f"rs{row_number}",
                    (row_number % 22) + 1,
                    row_number * 10,
                    "0.05",
                ]
            )

            row_number += 1

            if row_number % 10000 == 0:
                file.flush()

                if (
                    file_size_mb()
                    >= TARGET_SIZE_MB
                ):
                    break

    print(
        "Fixture created: "
        f"{file_size_mb():.2f} MiB"
    )


def validator(
    payload,
    config,
):
    """Convert accepted fields to typed Python values."""

    position = int(
        payload["position"]
    )

    if (
        REJECT_EVERY > 0
        and position // 10 % REJECT_EVERY == 0
    ):
        return {
            "record": payload,
            "errors": [
                {
                    "field_path": "position",
                    "reason_code": (
                        "BENCHMARK_REJECTION"
                    ),
                    "message": (
                        "Deterministic benchmark "
                        "rejection"
                    ),
                    "value_preview": str(
                        position
                    ),
                }
            ],
        }

    return {
        "record": {
            "variant_id": str(
                payload["variant_id"]
            ),
            "chromosome": int(
                payload["chromosome"]
            ),
            "position": position,
            "p_value": float(
                payload["p_value"]
            ),
        },
        "errors": [],
    }


class BenchmarkRepository:
    """Transaction-aware bounded repository used by the baseline."""

    def __init__(self) -> None:
        self.pending_typed = 0
        self.pending_rejected = 0
        self.committed_typed = 0
        self.committed_rejected = 0

    def stage_typed_records(
        self,
        *,
        job_id: UUID,
        batch_number: int,
        schema_configuration_version_id: UUID,
        target_profile_version_id: UUID,
        records: Sequence[TypedBatchRecord],
    ) -> int:
        self.pending_typed += len(
            records
        )
        return len(records)

    def stage_rejected_records(
        self,
        *,
        job_id: UUID,
        batch_number: int,
        schema_configuration_version_id: UUID,
        target_profile_version_id: UUID,
        records: Sequence[RejectedBatchRecord],
    ) -> int:
        self.pending_rejected += len(
            records
        )
        return len(records)

    def commit_pending(self) -> None:
        self.committed_typed += (
            self.pending_typed
        )
        self.committed_rejected += (
            self.pending_rejected
        )
        self.clear_pending()

    def rollback_pending(self) -> None:
        self.clear_pending()

    def clear_pending(self) -> None:
        self.pending_typed = 0
        self.pending_rejected = 0


class BenchmarkProgressStager:
    """Transaction-aware checkpoint/progress recorder."""

    def __init__(
        self,
        *,
        fail_once_batch: int | None,
    ) -> None:
        self.fail_once_batch = (
            fail_once_batch
        )
        self.failure_injected = False
        self.pending_progress = None
        self.last_committed_progress = None

    def stage_progress(
        self,
        *,
        job_id: UUID,
        progress: BatchProgress,
    ) -> None:
        if (
            self.fail_once_batch
            == progress.batch_number
            and not self.failure_injected
        ):
            self.failure_injected = True
            raise RuntimeError(
                "Injected benchmark transaction failure"
            )

        self.pending_progress = (
            progress
        )

    def commit_pending(self) -> None:
        if self.pending_progress is not None:
            self.last_committed_progress = (
                self.pending_progress
            )

        self.pending_progress = None

    def rollback_pending(self) -> None:
        self.pending_progress = None


class BenchmarkSession:
    """Minimal session that applies commit/rollback to benchmark state."""

    def __init__(
        self,
        repository: BenchmarkRepository,
        progress_stager: BenchmarkProgressStager,
    ) -> None:
        self.repository = repository
        self.progress_stager = (
            progress_stager
        )
        self.commit_count = 0
        self.rollback_count = 0

    def flush(self) -> None:
        return None

    def commit(self) -> None:
        self.repository.commit_pending()
        self.progress_stager.commit_pending()
        self.commit_count += 1

    def rollback(self) -> None:
        self.repository.rollback_pending()
        self.progress_stager.rollback_pending()
        self.rollback_count += 1


class BenchmarkBatchWriter:
    """Adapter from process_file batches to typed transactional batches."""

    def __init__(
        self,
        *,
        repository: BenchmarkRepository,
        session: BenchmarkSession,
        progress_stager: BenchmarkProgressStager,
    ) -> None:
        self.writer = (
            RepositoryTypedBatchWriter(
                repository
            )
        )
        self.session = session
        self.progress_stager = (
            progress_stager
        )
        self.max_batch_size = 0
        self.seen_batches = 0

    def __call__(
        self,
        job_id: str,
        batch_number: int,
        accepted_batch: list[dict],
        rejected_batch: list[dict],
    ) -> None:
        batch_size = (
            len(accepted_batch)
            + len(rejected_batch)
        )

        self.max_batch_size = max(
            self.max_batch_size,
            batch_size,
        )
        self.seen_batches += 1

        accepted_records = [
            TypedBatchRecord(
                source_record_number=(
                    item["record_index"]
                ),
                source_line=item.get(
                    "source_line"
                ),
                values=item[
                    "record_data"
                ],
            )
            for item in accepted_batch
        ]

        rejected_records = [
            RejectedBatchRecord(
                source_record_number=(
                    item["record_index"]
                ),
                source_line=item.get(
                    "source_line"
                ),
                record_data=item[
                    "record_data"
                ],
                errors=[
                    (
                        error
                        if isinstance(
                            error,
                            Mapping,
                        )
                        else {
                            "reason_code": (
                                "VALIDATION_ERROR"
                            ),
                            "message": str(
                                error
                            ),
                        }
                    )
                    for error in item[
                        "errors"
                    ]
                ],
            )
            for item in rejected_batch
        ]

        all_records = (
            accepted_batch
            + rejected_batch
        )

        last_record_index = max(
            item["record_index"]
            for item in all_records
        )

        source_lines = [
            item["source_line"]
            for item in all_records
            if item.get(
                "source_line"
            ) is not None
        ]

        last_source_line = (
            max(source_lines)
            if source_lines
            else None
        )

        commit_typed_batch_transaction(
            database_session=self.session,
            typed_batch_writer=self.writer,
            progress_stager=(
                self.progress_stager
            ),
            job_id=JOB_ID,
            batch_number=batch_number,
            schema_configuration_version_id=(
                SCHEMA_VERSION_ID
            ),
            target_profile_version_id=(
                TARGET_PROFILE_VERSION_ID
            ),
            last_record_index=(
                last_record_index
            ),
            last_source_line=(
                last_source_line
            ),
            accepted_records=(
                accepted_records
            ),
            rejected_records=(
                rejected_records
            ),
        )


def run_benchmark() -> None:
    """Run failure/resume baseline and print reproducible evidence."""

    repository = BenchmarkRepository()
    progress_stager = (
        BenchmarkProgressStager(
            fail_once_batch=FAIL_BATCH,
        )
    )
    session = BenchmarkSession(
        repository,
        progress_stager,
    )
    batch_writer = BenchmarkBatchWriter(
        repository=repository,
        session=session,
        progress_stager=progress_stager,
    )

    failure_observed = False

    tracemalloc.start()
    start_time = time.perf_counter()

    try:
        process_file(
            BENCHMARK_FILE,
            source_format="tsv",
            job_id=str(
                JOB_ID
            ),
            validator=validator,
            batch_writer=batch_writer,
            batch_size=BATCH_SIZE,
        )

    except RuntimeError as exc:
        if (
            str(exc)
            != "Injected benchmark transaction failure"
        ):
            raise

        failure_observed = True

    checkpoint = (
        progress_stager.last_committed_progress
    )

    resume_batch = (
        checkpoint.batch_number + 1
        if checkpoint is not None
        else 1
    )

    resumed_result = process_file(
        BENCHMARK_FILE,
        source_format="tsv",
        job_id=str(
            JOB_ID
        ),
        validator=validator,
        batch_writer=batch_writer,
        batch_size=BATCH_SIZE,
        start_batch=resume_batch,
    )

    elapsed = (
        time.perf_counter()
        - start_time
    )

    _, peak_bytes = (
        tracemalloc.get_traced_memory()
    )
    tracemalloc.stop()

    size_mb = file_size_mb()

    processed = (
        repository.committed_typed
        + repository.committed_rejected
    )

    throughput = (
        size_mb / elapsed
        if elapsed > 0
        else 0.0
    )

    bounded = (
        batch_writer.max_batch_size
        <= BATCH_SIZE
    )

    retry_pass = (
        failure_observed
        and session.rollback_count == 1
        and repository.pending_typed == 0
        and repository.pending_rejected == 0
        and checkpoint is not None
        and resume_batch
        == checkpoint.batch_number + 1
        and processed
        == (
            repository.committed_typed
            + repository.committed_rejected
        )
    )

    print()
    print(
        "Pallavi Week 10 typed-persistence baseline"
    )
    print(
        "------------------------------------------"
    )
    print(
        "Baseline type: service-layer typed "
        "persistence"
    )
    print(
        f"Fixture: {BENCHMARK_FILE}"
    )
    print(
        f"File size: {size_mb:.2f} MiB"
    )
    print(
        f"Record count: {processed}"
    )
    print(
        f"Batch size limit: {BATCH_SIZE}"
    )
    print(
        "Maximum observed batch: "
        f"{batch_writer.max_batch_size}"
    )
    print(
        "Final batch number: "
        f"{resumed_result['completed_batches']}"
    )
    print(
        "Accepted / typed inserted: "
        f"{repository.committed_typed}"
    )
    print(
        "Rejected: "
        f"{repository.committed_rejected}"
    )
    print(
        "Processed reconciliation: "
        f"{processed}"
    )
    print(
        "Processing + retry time: "
        f"{elapsed:.2f} seconds"
    )
    print(
        "Throughput: "
        f"{throughput:.2f} MiB/s"
    )
    print(
        "Peak traced Python memory: "
        f"{peak_bytes / (1024 * 1024):.2f} MiB"
    )
    print(
        "Committed batches: "
        f"{session.commit_count}"
    )
    print(
        "Rollbacks: "
        f"{session.rollback_count}"
    )
    print(
        "Injected failure batch: "
        f"{FAIL_BATCH}"
    )
    print(
        "Last committed batch before retry: "
        f"{checkpoint.batch_number if checkpoint else 0}"
    )
    print(
        f"Resume batch: {resume_batch}"
    )
    print(
        "Bounded-memory batch check: "
        f"{'PASS' if bounded else 'FAIL'}"
    )
    print(
        "Retry/rollback check: "
        f"{'PASS' if retry_pass else 'FAIL'}"
    )

    if not bounded:
        raise RuntimeError(
            "Observed batch exceeded configured batch size"
        )

    if not retry_pass:
        raise RuntimeError(
            "Retry/rollback baseline check failed"
        )


if __name__ == "__main__":
    create_large_tsv()
    run_benchmark()
