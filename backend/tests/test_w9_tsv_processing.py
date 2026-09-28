"""Week 9 TSV processor integration tests."""

from pathlib import Path

from app.services.file_processor import (
    iterate_records,
    process_file,
)

TEST_JOB_ID = (
    "22222222-2222-2222-2222-222222222222"
)


def write_tsv(
    tmp_path: Path,
    content: str,
) -> Path:
    path = tmp_path / "sample.tsv"
    path.write_text(
        content,
        encoding="utf-8",
        newline="",
    )
    return path


def test_tsv_dispatch_reaches_tsv_reader(
    tmp_path,
):
    path = write_tsv(
        tmp_path,
        (
            "variant_id\tposition\n"
            "rs1\t100\n"
            "rs2\t200\n"
        ),
    )

    records = list(
        iterate_records(path, "tsv")
    )

    assert len(records) == 2

    assert records[0]["payload"] == {
        "variant_id": "rs1",
        "position": "100",
    }

    assert records[0]["source_line"] == 2


def test_dot_tsv_format_is_normalised(
    tmp_path,
):
    path = write_tsv(
        tmp_path,
        (
            "variant_id\tposition\n"
            "rs1\t100\n"
        ),
    )

    records = list(
        iterate_records(path, ".tsv")
    )

    assert len(records) == 1
    assert records[0]["record_index"] == 1


def test_tsv_processing_respects_batch_size(
    tmp_path,
):
    path = write_tsv(
        tmp_path,
        (
            "variant_id\tposition\n"
            "rs1\t100\n"
            "rs2\t200\n"
            "rs3\t300\n"
            "rs4\t400\n"
            "rs5\t500\n"
        ),
    )

    observed_batches = []

    def batch_writer(
        job_id,
        batch_number,
        accepted,
        rejected,
    ):
        observed_batches.append(
            (
                batch_number,
                len(accepted) + len(rejected),
            )
        )

    result = process_file(
        file_location=path,
        source_format="tsv",
        job_id=TEST_JOB_ID,
        validator=lambda payload, config: [],
        batch_writer=batch_writer,
        batch_size=2,
    )

    assert observed_batches == [
        (1, 2),
        (2, 2),
        (3, 1),
    ]

    assert result["processed_count"] == 5
    assert result["accepted_count"] == 5
    assert result["rejected_count"] == 0
    assert result["completed_batches"] == 3


def test_malformed_tsv_row_is_rejected_without_stopping_job(
    tmp_path,
):
    path = write_tsv(
        tmp_path,
        (
            "variant_id\tposition\tp_value\n"
            "rs1\t100\t0.05\n"
            "rs2\t200\n"
            "rs3\t300\t0.01\n"
        ),
    )

    rejected_seen = []

    def batch_writer(
        job_id,
        batch_number,
        accepted,
        rejected,
    ):
        rejected_seen.extend(rejected)

    result = process_file(
        file_location=path,
        source_format="tsv",
        job_id=TEST_JOB_ID,
        validator=lambda payload, config: [],
        batch_writer=batch_writer,
        batch_size=2,
    )

    assert result["processed_count"] == 3
    assert result["accepted_count"] == 2
    assert result["rejected_count"] == 1

    assert len(rejected_seen) == 1
    assert rejected_seen[0]["record_index"] == 2
    assert rejected_seen[0]["source_line"] == 3

    assert rejected_seen[0]["errors"][0][
        "reason_code"
    ] == "PARSE_ERROR"


def test_tsv_resume_starts_from_next_uncommitted_batch(
    tmp_path,
):
    path = write_tsv(
        tmp_path,
        (
            "variant_id\tposition\n"
            "rs1\t100\n"
            "rs2\t200\n"
            "rs3\t300\n"
            "rs4\t400\n"
            "rs5\t500\n"
        ),
    )

    written_batches = []
    checkpoints = []

    def batch_writer(
        job_id,
        batch_number,
        accepted,
        rejected,
    ):
        written_batches.append(batch_number)

    def checkpoint_callback(
        job_id,
        batch_number,
        processed_count,
    ):
        checkpoints.append(
            (
                batch_number,
                processed_count,
            )
        )

    result = process_file(
        file_location=path,
        source_format="tsv",
        job_id=TEST_JOB_ID,
        validator=lambda payload, config: [],
        batch_writer=batch_writer,
        checkpoint_callback=checkpoint_callback,
        batch_size=2,
        start_batch=2,
    )

    assert written_batches == [2, 3]

    assert checkpoints == [
        (2, 2),
        (3, 3),
    ]

    assert result["processed_count"] == 3
    assert result["accepted_count"] == 3
    assert result["rejected_count"] == 0
    assert result["completed_batches"] == 3
