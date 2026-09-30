"""Week 9 tests for the streaming TSV reader."""

from pathlib import Path

import pytest

from app.services.tsv_reader import (
    TSVParseError,
    iterate_tsv_records,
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


def test_valid_tsv_records_are_streamed(
    tmp_path,
):
    path = write_tsv(
        tmp_path,
        (
            "variant_id\tchromosome\tposition\tp_value\n"
            "rs1\t1\t100\t0.05\n"
            "rs2\t2\t200\t0.01\n"
        ),
    )

    records = list(
        iterate_tsv_records(path)
    )

    assert len(records) == 2

    assert records[0] == {
        "record_index": 1,
        "source_line": 2,
        "payload": {
            "variant_id": "rs1",
            "chromosome": "1",
            "position": "100",
            "p_value": "0.05",
        },
        "parse_errors": [],
    }

    assert records[1]["record_index"] == 2
    assert records[1]["source_line"] == 3


def test_quoted_tab_remains_inside_field(
    tmp_path,
):
    path = write_tsv(
        tmp_path,
        (
            "variant_id\tdescription\tposition\n"
            'rs1\t"gene\tregion"\t100\n'
        ),
    )

    records = list(
        iterate_tsv_records(path)
    )

    assert len(records) == 1
    assert (
        records[0]["payload"]["description"]
        == "gene\tregion"
    )
    assert records[0]["parse_errors"] == []


def test_blank_lines_preserve_physical_source_line(
    tmp_path,
):
    path = write_tsv(
        tmp_path,
        (
            "variant_id\tposition\n"
            "rs1\t100\n"
            "\n"
            "rs2\t200\n"
        ),
    )

    records = list(
        iterate_tsv_records(path)
    )

    assert [
        record["record_index"]
        for record in records
    ] == [1, 2]

    assert [
        record["source_line"]
        for record in records
    ] == [2, 4]


def test_utf8_values_are_supported(
    tmp_path,
):
    path = write_tsv(
        tmp_path,
        (
            "sample_id\tdescription\n"
            "S1\tcafé genomic sample\n"
            "S2\t患者 sample\n"
        ),
    )

    records = list(
        iterate_tsv_records(path)
    )

    assert (
        records[0]["payload"]["description"]
        == "café genomic sample"
    )

    assert (
        records[1]["payload"]["description"]
        == "患者 sample"
    )


@pytest.mark.parametrize(
    "content",
    [
        "",
        "\n\n",
        "\t\n",
    ],
)
def test_missing_header_is_rejected(
    tmp_path,
    content,
):
    path = write_tsv(
        tmp_path,
        content,
    )

    with pytest.raises(
        TSVParseError,
        match="header is missing",
    ):
        list(
            iterate_tsv_records(path)
        )


def test_empty_header_column_is_rejected(
    tmp_path,
):
    path = write_tsv(
        tmp_path,
        (
            "variant_id\t\tposition\n"
            "rs1\t1\t100\n"
        ),
    )

    with pytest.raises(
        TSVParseError,
        match="empty column name",
    ):
        list(
            iterate_tsv_records(path)
        )


def test_duplicate_header_is_rejected(
    tmp_path,
):
    path = write_tsv(
        tmp_path,
        (
            "variant_id\tposition\tposition\n"
            "rs1\t100\t100\n"
        ),
    )

    with pytest.raises(
        TSVParseError,
        match="duplicate column names",
    ):
        list(
            iterate_tsv_records(path)
        )


@pytest.mark.parametrize(
    "row",
    [
        "rs1\t100",
        "rs1\t100\t0.05\textra",
    ],
)
def test_malformed_column_count_becomes_rejected_record(
    tmp_path,
    row,
):
    path = write_tsv(
        tmp_path,
        (
            "variant_id\tposition\tp_value\n"
            f"{row}\n"
            "rs2\t200\t0.01\n"
        ),
    )

    records = list(
        iterate_tsv_records(path)
    )

    assert len(records) == 2

    malformed = records[0]

    assert malformed["record_index"] == 1
    assert malformed["source_line"] == 2

    assert malformed["parse_errors"][0][
        "reason_code"
    ] == "PARSE_ERROR"

    assert records[1]["record_index"] == 2
    assert records[1]["source_line"] == 3
    assert records[1]["parse_errors"] == []


def test_reader_is_lazy_and_does_not_return_a_list(
    tmp_path,
):
    path = write_tsv(
        tmp_path,
        (
            "variant_id\tposition\n"
            "rs1\t100\n"
        ),
    )

    records = iterate_tsv_records(path)

    assert iter(records) is records
