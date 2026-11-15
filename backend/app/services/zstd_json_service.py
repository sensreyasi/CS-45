"""Bounded Zstandard JSON decompression support."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

import zstandard

DEFAULT_CHUNK_SIZE = 1024 * 1024


class ZstdInputError(ValueError):
    """Raised when compressed input cannot be safely decompressed."""


class ZstdDecompressedLimitError(ZstdInputError):
    """Raised when decompressed data exceeds the configured limit."""


def _validate_positive_limit(
    max_decompressed_bytes: int,
) -> None:
    if (
        isinstance(max_decompressed_bytes, bool)
        or max_decompressed_bytes <= 0
    ):
        raise ValueError(
            "max_decompressed_bytes must be a positive integer"
        )


def _validate_chunk_size(
    chunk_size: int,
) -> None:
    if (
        isinstance(chunk_size, bool)
        or chunk_size <= 0
    ):
        raise ValueError(
            "chunk_size must be a positive integer"
        )


@contextmanager
def decompress_json_zst_to_temporary_file(
    source_path: str | Path,
    *,
    max_decompressed_bytes: int,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> Iterator[Path]:
    """
    Stream a .json.zst source into a bounded temporary JSON file.

    The caller receives the temporary path only for the duration
    of the context manager. Cleanup occurs on success and failure.
    """

    _validate_positive_limit(
        max_decompressed_bytes
    )
    _validate_chunk_size(
        chunk_size
    )

    compressed_path = Path(
        source_path
    )

    if not compressed_path.is_file():
        raise ZstdInputError(
            "Compressed source file does not exist."
        )

    temporary_path: Path | None = None

    try:
        with NamedTemporaryFile(
            mode="wb",
            suffix=".json",
            prefix="cs45-zstd-",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(
                temporary_file.name
            )

            total_decompressed = 0

            try:
                with compressed_path.open(
                    "rb"
                ) as compressed_stream:
                    decompressor = (
                        zstandard.ZstdDecompressor()
                    )

                    with decompressor.stream_reader(
                        compressed_stream,
                        read_across_frames=True,
                    ) as reader:
                        while True:
                            chunk = reader.read(
                                chunk_size
                            )

                            if not chunk:
                                break

                            total_decompressed += len(
                                chunk
                            )

                            if (
                                total_decompressed
                                > max_decompressed_bytes
                            ):
                                raise (
                                    ZstdDecompressedLimitError(
                                        "Decompressed input "
                                        "exceeds the configured "
                                        "size limit."
                                    )
                                )

                            temporary_file.write(
                                chunk
                            )

            except ZstdDecompressedLimitError:
                raise

            except zstandard.ZstdError as exc:
                raise ZstdInputError(
                    "Compressed input is not valid "
                    "Zstandard data."
                ) from exc

        if temporary_path is None:
            raise ZstdInputError(
                "Temporary JSON file was not created."
            )

        if temporary_path.stat().st_size == 0:
            raise ZstdInputError(
                "Decompressed JSON input is empty."
            )

        yield temporary_path

    finally:
        if temporary_path is not None:
            temporary_path.unlink(
                missing_ok=True
            )
