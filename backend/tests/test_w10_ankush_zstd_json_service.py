"""Tests for bounded Zstandard JSON decompression."""

import json
from pathlib import Path

import pytest
import zstandard

from app.services.zstd_json_service import (
    ZstdDecompressedLimitError,
    ZstdInputError,
    decompress_json_zst_to_temporary_file,
)


def write_zstd_file(
    path: Path,
    payload: bytes,
) -> None:
    compressor = (
        zstandard.ZstdCompressor()
    )

    path.write_bytes(
        compressor.compress(payload)
    )


def test_valid_zstd_json_is_decompressed(
    tmp_path,
):
    source = tmp_path / "sample.json.zst"

    expected = [
        {
            "sample_id": "ANK-001",
            "value": 42,
        }
    ]

    write_zstd_file(
        source,
        json.dumps(expected).encode(
            "utf-8"
        ),
    )

    with decompress_json_zst_to_temporary_file(
        source,
        max_decompressed_bytes=4096,
        chunk_size=8,
    ) as decompressed_path:
        assert decompressed_path.exists()

        actual = json.loads(
            decompressed_path.read_text(
                encoding="utf-8"
            )
        )

        assert actual == expected


def test_temporary_file_is_removed_after_success(
    tmp_path,
):
    source = tmp_path / "sample.json.zst"

    write_zstd_file(
        source,
        b'[{"value":1}]',
    )

    with decompress_json_zst_to_temporary_file(
        source,
        max_decompressed_bytes=4096,
    ) as decompressed_path:
        retained_path = decompressed_path

        assert retained_path.exists()

    assert retained_path.exists() is False


def test_decompressed_limit_is_enforced(
    tmp_path,
):
    source = tmp_path / "large.json.zst"

    write_zstd_file(
        source,
        (
            b'{"value":"'
            + (b"x" * 500)
            + b'"}'
        ),
    )

    with pytest.raises(
        ZstdDecompressedLimitError,
        match="exceeds",
    ), decompress_json_zst_to_temporary_file(
        source,
        max_decompressed_bytes=100,
        chunk_size=32,
    ):
        pass


def test_limit_failure_removes_temporary_file(
    tmp_path,
    monkeypatch,
):
    source = tmp_path / "large.json.zst"

    write_zstd_file(
        source,
        b"x" * 500,
    )

    before = set(
        Path("/tmp").glob(
            "cs45-zstd-*.json"
        )
    )

    with pytest.raises(
        ZstdDecompressedLimitError,
    ), decompress_json_zst_to_temporary_file(
        source,
        max_decompressed_bytes=10,
        chunk_size=8,
    ):
        pass

    after = set(
        Path("/tmp").glob(
            "cs45-zstd-*.json"
        )
    )

    assert after == before


def test_corrupt_zstd_is_rejected(
    tmp_path,
):
    source = tmp_path / "corrupt.json.zst"

    source.write_bytes(
        b"this-is-not-zstandard"
    )

    with pytest.raises(
        ZstdInputError,
        match="valid Zstandard",
    ), decompress_json_zst_to_temporary_file(
        source,
        max_decompressed_bytes=4096,
    ):
        pass


def test_missing_source_is_rejected(
    tmp_path,
):
    source = (
        tmp_path / "missing.json.zst"
    )

    with pytest.raises(
        ZstdInputError,
        match="does not exist",
    ), decompress_json_zst_to_temporary_file(
        source,
        max_decompressed_bytes=4096,
    ):
        pass


@pytest.mark.parametrize(
    "limit",
    [
        0,
        -1,
        True,
    ],
)
def test_invalid_decompressed_limit_is_rejected(
    tmp_path,
    limit,
):
    source = tmp_path / "sample.json.zst"

    write_zstd_file(
        source,
        b"{}",
    )

    with pytest.raises(
        ValueError,
        match="positive integer",
    ), decompress_json_zst_to_temporary_file(
        source,
        max_decompressed_bytes=limit,
    ):
        pass


@pytest.mark.parametrize(
    "chunk_size",
    [
        0,
        -1,
        True,
    ],
)
def test_invalid_chunk_size_is_rejected(
    tmp_path,
    chunk_size,
):
    source = tmp_path / "sample.json.zst"

    write_zstd_file(
        source,
        b"{}",
    )

    with pytest.raises(
        ValueError,
        match="positive integer",
    ), decompress_json_zst_to_temporary_file(
        source,
        max_decompressed_bytes=4096,
        chunk_size=chunk_size,
    ):
        pass


def test_truncated_zstd_is_rejected(
    tmp_path,
):
    source = tmp_path / "truncated.json.zst"

    payload = (
        b'[{"sample_id":"ANK-TRUNC","value":42}]'
        * 20
    )

    compressed = (
        zstandard.ZstdCompressor().compress(
            payload
        )
    )

    source.write_bytes(
        compressed[:-8]
    )

    with pytest.raises(
        ZstdInputError,
    ), decompress_json_zst_to_temporary_file(
        source,
        max_decompressed_bytes=4096,
        chunk_size=16,
    ):
        pass
