import hashlib
import os
import uuid
from pathlib import Path
from typing import BinaryIO

DEFAULT_MAX_UPLOAD_SIZE_MB = 10

MAX_UPLOAD_SIZE_MB = int(
    os.getenv(
        "MAX_UPLOAD_SIZE_MB",
        str(DEFAULT_MAX_UPLOAD_SIZE_MB),
    )
)

MAX_UPLOAD_SIZE_BYTES = (
    MAX_UPLOAD_SIZE_MB * 1024 * 1024
)

ALLOWED_FORMATS = {
    ".csv": "csv",
    ".tsv": "tsv",
    ".json": "json",
    ".ndjson": "ndjson",
    ".json.zst": "json_zst",
}


class StorageError(Exception):
    """Raised when controlled storage fails."""


class UploadTooLargeError(StorageError):
    """Raised when an upload exceeds the configured size limit."""


def detect_source_format(filename: str) -> str:
    lowered = filename.lower()

    extension = (
        ".json.zst"
        if lowered.endswith(".json.zst")
        else Path(filename).suffix.lower()
    )

    if extension not in ALLOWED_FORMATS:
        raise StorageError(
            "Unsupported source format. "
            "Only CSV, TSV, JSON, NDJSON and JSON Zstandard "
            "are allowed."
        )

    return ALLOWED_FORMATS[extension]


def generate_storage_key(
    source_format: str,
) -> str:
    if source_format not in {
        "csv",
        "tsv",
        "json",
        "ndjson",
        "json_zst",
    }:
        raise StorageError(
            "Unsupported source format."
        )

    unique_id = uuid.uuid4().hex

    extension = (
        "json.zst"
        if source_format == "json_zst"
        else source_format
    )

    return (
        f"raw/"
        f"{unique_id}."
        f"{extension}"
    )

def generate_result_storage_key(
    job_id: str,
    result_type: str,
) -> str:
    """
    Generate a controlled NDJSON result-object key.

    Result files are grouped by ingestion job and
    separated into accepted and rejected outputs.
    """

    try:
        normalised_job_id = str(
            uuid.UUID(str(job_id))
        )
    except (
        TypeError,
        ValueError,
        AttributeError,
    ) as exc:
        raise StorageError(
            "job_id must be a valid UUID."
        ) from exc

    cleaned_result_type = str(
        result_type
    ).strip().lower()

    if cleaned_result_type not in {
        "accepted",
        "rejected",
    }:
        raise StorageError(
            "Result type must be accepted or rejected."
        )

    return (
        f"results/{normalised_job_id}/"
        f"{cleaned_result_type}.ndjson"
    )

def calculate_sha256_stream(
    stream: BinaryIO,
    chunk_size: int = 1024 * 1024,
) -> tuple[str, int]:
    """
    Calculate SHA-256 without loading the whole file
    into memory.
    """

    hasher = hashlib.sha256()
    total_size = 0

    while True:
        chunk = stream.read(chunk_size)

        if not chunk:
            break

        total_size += len(chunk)

        if total_size > MAX_UPLOAD_SIZE_BYTES:
            raise UploadTooLargeError(
                "Upload exceeds the configured "
                f"{MAX_UPLOAD_SIZE_MB} MB limit."
            )

        hasher.update(chunk)

    if total_size == 0:
        raise StorageError(
            "Empty uploads are not allowed."
        )

    stream.seek(0)

    return hasher.hexdigest(), total_size


class LocalStorageService:
    """
    Local controlled-storage implementation.

    This is used for isolated development/testing.
    It can later be replaced by the MinIO adapter
    without changing callers.
    """

    def __init__(
        self,
        base_directory: str | Path,
    ):
        self.base_directory = Path(
            base_directory
        ).resolve()

        self.base_directory.mkdir(
            parents=True,
            exist_ok=True,
        )

    def delete_object(
        self,
        storage_key: str,
    ) -> None:
        destination = (
            self.base_directory / storage_key
        ).resolve()

        try:
            destination.relative_to(
                self.base_directory
            )
        except ValueError as exc:
            raise StorageError(
                "Unsafe storage key."
            ) from exc

        try:
            destination.unlink(
                missing_ok=True
            )
        except Exception as exc:
            raise StorageError(
                "Stored object cleanup failed."
            ) from exc

    def download_to_stream(
        self,
        storage_key: str,
        output_stream: BinaryIO,
        chunk_size: int = 1024 * 1024,
    ) -> None:
        """
        Copy a stored object into a caller-owned stream
        using bounded chunks.
        """

        if chunk_size < 1:
            raise StorageError(
                "Download chunk size must be positive."
            )

        source = (
            self.base_directory / storage_key
        ).resolve()

        try:
            source.relative_to(
                self.base_directory
            )
        except ValueError as exc:
            raise StorageError(
                "Unsafe storage key."
            ) from exc

        if not source.is_file():
            raise StorageError(
                "Stored object does not exist."
            )

        try:
            with source.open("rb") as input_stream:
                while True:
                    chunk = input_stream.read(
                        chunk_size
                    )

                    if not chunk:
                        break

                    output_stream.write(chunk)

            output_stream.seek(0)

        except StorageError:
            raise

        except Exception as exc:
            raise StorageError(
                "Stored object download failed."
            ) from exc

    def store_stream(
        self,
        stream: BinaryIO,
        storage_key: str,
        chunk_size: int = 1024 * 1024,
    ) -> str:
        destination = (
            self.base_directory / storage_key
        ).resolve()

        try:
            destination.relative_to(
                self.base_directory
            )
        except ValueError as exc:
            raise StorageError(
                "Unsafe storage key."
            ) from exc

        destination.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        try:
            with destination.open("wb") as output:
                while True:
                    chunk = stream.read(
                        chunk_size
                    )

                    if not chunk:
                        break

                    output.write(chunk)

        except Exception:
            destination.unlink(
                missing_ok=True
            )
            raise

        finally:
            stream.seek(0)

        # Safe logical reference only.
        # Never return the host filesystem path.
        return storage_key
