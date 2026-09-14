import csv
import os
import time
from pathlib import Path

from app.services.file_processor import process_file


BENCHMARK_FILE = Path("pallavi_large_test.csv")
TARGET_SIZE_MB = 100
BATCH_SIZE = 1000
JOB_ID = "benchmark-pallavi-001"


def create_large_csv():
    if BENCHMARK_FILE.exists():
        print(
            f"Benchmark file already exists: "
            f"{BENCHMARK_FILE}"
        )
        return

    print("Creating synthetic CSV benchmark...")

    row_number = 1

    with BENCHMARK_FILE.open(
        "w",
        newline="",
        encoding="utf-8",
    ) as file:
        writer = csv.writer(file)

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

                size_mb = (
                    os.path.getsize(
                        BENCHMARK_FILE
                    )
                    / (1024 * 1024)
                )

                if size_mb >= TARGET_SIZE_MB:
                    break

    print(
        f"Created approximately "
        f"{size_mb:.2f} MB"
    )


def validator(payload, config):
    return []


def run_benchmark():
    start_time = time.perf_counter()

    result = process_file(
        BENCHMARK_FILE,
        source_format="csv",
        job_id=JOB_ID,
        validator=validator,
        batch_size=BATCH_SIZE,
    )

    elapsed = (
        time.perf_counter()
        - start_time
    )

    size_mb = (
        os.path.getsize(BENCHMARK_FILE)
        / (1024 * 1024)
    )

    print()
    print("Pallavi file-processing benchmark")
    print("--------------------------------")
    print(f"File size: {size_mb:.2f} MB")
    print(f"Batch size: {BATCH_SIZE}")
    print(
        f"Processed rows: "
        f"{result['processed_count']}"
    )
    print(
        f"Accepted rows: "
        f"{result['accepted_count']}"
    )
    print(
        f"Rejected rows: "
        f"{result['rejected_count']}"
    )
    print(
        f"Completed batches: "
        f"{result['completed_batches']}"
    )
    print(
        f"Processing time: "
        f"{elapsed:.2f} seconds"
    )


if __name__ == "__main__":
    create_large_csv()
    run_benchmark()
    