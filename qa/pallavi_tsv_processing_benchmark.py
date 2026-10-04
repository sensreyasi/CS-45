import csv
import os
import tempfile
import time
import tracemalloc
from pathlib import Path

from app.services.file_processor import process_file

BENCHMARK_FILE = (
    Path(tempfile.gettempdir())
    / "cs45_pallavi_large_test.tsv"
)
TARGET_SIZE_MB = 100
BATCH_SIZE = 1000
JOB_ID = "benchmark-pallavi-tsv-001"


def file_size_mb() -> float:
    return (
        os.path.getsize(BENCHMARK_FILE)
        / (1024 * 1024)
    )


def create_large_tsv() -> None:
    if BENCHMARK_FILE.exists():
        if file_size_mb() >= TARGET_SIZE_MB:
            print(
                "Reusing existing TSV benchmark file: "
                f"{BENCHMARK_FILE}"
            )
            return

        BENCHMARK_FILE.unlink()

    print("Creating synthetic TSV benchmark...")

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
                    0.05,
                ]
            )

            row_number += 1

            if row_number % 10000 == 0:
                file.flush()

                if file_size_mb() >= TARGET_SIZE_MB:
                    break

    print(
        "Created TSV benchmark: "
        f"{file_size_mb():.2f} MB"
    )
    print(
        "Generated data rows: "
        f"{row_number - 1}"
    )


def validator(payload, config):
    return []


def run_benchmark() -> None:
    metrics = {
        "max_batch_size": 0,
        "written_batches": 0,
    }

    def batch_writer(
        job_id,
        batch_number,
        accepted,
        rejected,
    ):
        batch_size = (
            len(accepted)
            + len(rejected)
        )

        metrics["max_batch_size"] = max(
            metrics["max_batch_size"],
            batch_size,
        )

        metrics["written_batches"] += 1

    tracemalloc.start()
    start_time = time.perf_counter()

    result = process_file(
        BENCHMARK_FILE,
        source_format="tsv",
        job_id=JOB_ID,
        validator=validator,
        batch_writer=batch_writer,
        batch_size=BATCH_SIZE,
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

    throughput = (
        size_mb / elapsed
        if elapsed > 0
        else 0
    )

    bounded = (
        metrics["max_batch_size"]
        <= BATCH_SIZE
    )

    print()
    print("Pallavi TSV processing benchmark")
    print("--------------------------------")
    print(f"File size: {size_mb:.2f} MB")
    print(f"Batch size limit: {BATCH_SIZE}")
    print(
        "Maximum observed batch: "
        f"{metrics['max_batch_size']}"
    )
    print(
        "Written batches: "
        f"{metrics['written_batches']}"
    )
    print(
        "Processed rows: "
        f"{result['processed_count']}"
    )
    print(
        "Accepted rows: "
        f"{result['accepted_count']}"
    )
    print(
        "Rejected rows: "
        f"{result['rejected_count']}"
    )
    print(
        "Completed batches: "
        f"{result['completed_batches']}"
    )
    print(
        "Processing time: "
        f"{elapsed:.2f} seconds"
    )
    print(
        "Throughput: "
        f"{throughput:.2f} MB/s"
    )
    print(
        "Peak traced Python memory: "
        f"{peak_bytes / (1024 * 1024):.2f} MB"
    )
    print(
        "Bounded batch check: "
        f"{'PASS' if bounded else 'FAIL'}"
    )

    if not bounded:
        raise RuntimeError(
            "Observed batch exceeded "
            "configured batch size"
        )


if __name__ == "__main__":
    create_large_tsv()
    run_benchmark()
