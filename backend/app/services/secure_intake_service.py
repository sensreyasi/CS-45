from typing import Any, BinaryIO, Protocol

from fastapi import UploadFile

from app.services.file_security import (
    detect_source_format,
    validate_content_type,
    validate_extension,
)
from app.services.storage_service import (
    calculate_sha256_stream,
    generate_storage_key,
)


class StorageBackend(Protocol):
    """Storage contract supported by local and S3 backends."""

    def store_stream(
        self,
        stream: BinaryIO,
        storage_key: str,
        chunk_size: int = 1024 * 1024,
    ) -> str:
        ...

    def download_to_stream(
        self,
        storage_key: str,
        output_stream: BinaryIO,
        chunk_size: int = 1024 * 1024,
    ) -> None:
        """
        Download an object into a caller-owned stream
        without loading the complete object into memory.
        """
        ...

    def delete_object(
        self,
        storage_key: str,
    ) -> None:
        ...


async def store_secure_raw_upload(
    file: UploadFile,
    storage_service: StorageBackend,
) -> dict[str, Any]:
    """
    Securely store a raw CSV, TSV, JSON, NDJSON or JSON Zstandard upload.

    The original filename is metadata only.
    The storage location uses a server-generated key.
    """

    original_filename = file.filename or ""

    validate_extension(original_filename)

    validate_content_type(
        file.content_type,
        original_filename,
    )

    source_format = detect_source_format(
        original_filename
    )

    try:
        await file.seek(0)

        checksum_sha256, size_bytes = (
            calculate_sha256_stream(file.file)
        )

        storage_key = generate_storage_key(
            source_format
        )

        await file.seek(0)

        storage_reference = (
            storage_service.store_stream(
                file.file,
                storage_key,
            )
        )

        return {
            "original_filename": original_filename,
            "source_format": source_format,
            "content_type": file.content_type,
            "size_bytes": size_bytes,
            "sha256": checksum_sha256,
            "storage_key": storage_key,
            "storage_reference": storage_reference,
        }

    finally:
        await file.seek(0)
