from __future__ import annotations

from tempfile import SpooledTemporaryFile
from typing import Any

import httpx

from app.services.file_security import (
    validate_content_type,
    validate_extension,
)
from app.services.secure_intake_service import StorageBackend
from app.services.storage_service import (
    MAX_UPLOAD_SIZE_BYTES,
    StorageError,
    calculate_sha256_stream,
    detect_source_format,
    generate_storage_key,
)


GOOGLE_DRIVE_API_BASE = "https://www.googleapis.com/drive/v3/files"
DOWNLOAD_CHUNK_SIZE = 1024 * 1024


class GoogleDriveImportError(Exception):
    """Raised when an authorized Google Drive import fails."""


def _drive_error_for_status(status_code: int) -> GoogleDriveImportError:
    if status_code == 401:
        return GoogleDriveImportError(
            "Google authorization expired or is invalid."
        )

    if status_code == 403:
        return GoogleDriveImportError(
            "Google Drive file access was denied."
        )

    if status_code == 404:
        return GoogleDriveImportError(
            "Google Drive file was not found or is unavailable."
        )

    return GoogleDriveImportError(
        "Google Drive retrieval failed."
    )


async def retrieve_and_store_drive_file(
    *,
    file_id: str,
    access_token: str,
    storage_service: StorageBackend,
    client: httpx.AsyncClient | None = None,
    max_file_bytes: int = MAX_UPLOAD_SIZE_BYTES,
) -> dict[str, Any]:
    """
    Retrieve one authorized Google Drive file and store it using
    the existing raw-storage safeguards.

    Authorization values are used only for the live Google request.
    They are never returned in persisted metadata.
    """

    if not str(file_id).strip():
        raise GoogleDriveImportError(
            "Google Drive file identifier is required."
        )

    if not str(access_token).strip():
        raise GoogleDriveImportError(
            "Google authorization is required."
        )

    owns_client = client is None

    if client is None:
        client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0)
        )

    headers = {
        "Authorization": f"Bearer {access_token}",
    }

    storage_key: str | None = None

    try:
        metadata_response = await client.get(
            f"{GOOGLE_DRIVE_API_BASE}/{file_id}",
            params={
                "fields": "id,name,mimeType,size",
            },
            headers=headers,
        )

        if metadata_response.status_code != 200:
            raise _drive_error_for_status(
                metadata_response.status_code
            )

        try:
            metadata = metadata_response.json()
        except ValueError as exc:
            raise GoogleDriveImportError(
                "Google Drive returned invalid file metadata."
            ) from exc

        original_filename = str(
            metadata.get("name") or ""
        ).strip()

        content_type = str(
            metadata.get("mimeType")
            or "application/octet-stream"
        ).strip()

        validate_extension(original_filename)
        validate_content_type(
            content_type,
            original_filename,
        )

        source_format = detect_source_format(
            original_filename
        )

        declared_size = metadata.get("size")

        if declared_size is not None:
            try:
                declared_size_int = int(declared_size)
            except (TypeError, ValueError) as exc:
                raise GoogleDriveImportError(
                    "Google Drive returned invalid file size metadata."
                ) from exc

            if declared_size_int > max_file_bytes:
                raise GoogleDriveImportError(
                    "Google Drive file exceeds the configured maximum size."
                )

        download_url = (
            f"{GOOGLE_DRIVE_API_BASE}/{file_id}"
        )

        with SpooledTemporaryFile(
            max_size=max_file_bytes
        ) as temporary_file:
            async with client.stream(
                "GET",
                download_url,
                params={"alt": "media"},
                headers=headers,
            ) as response:
                if response.status_code != 200:
                    raise _drive_error_for_status(
                        response.status_code
                    )

                total_received = 0

                async for chunk in response.aiter_bytes(
                    DOWNLOAD_CHUNK_SIZE
                ):
                    if not chunk:
                        continue

                    total_received += len(chunk)

                    if total_received > max_file_bytes:
                        raise GoogleDriveImportError(
                            "Google Drive file exceeds the configured maximum size."
                        )

                    temporary_file.write(chunk)

            if total_received == 0:
                raise GoogleDriveImportError(
                    "Google Drive file is empty."
                )

            temporary_file.seek(0)

            checksum_sha256, size_bytes = (
                calculate_sha256_stream(
                    temporary_file
                )
            )

            if size_bytes != total_received:
                raise GoogleDriveImportError(
                    "Google Drive transfer verification failed."
                )

            storage_key = generate_storage_key(
                source_format
            )

            temporary_file.seek(0)

            try:
                storage_reference = (
                    storage_service.store_stream(
                        temporary_file,
                        storage_key,
                    )
                )
            except Exception:
                try:
                    storage_service.delete_object(
                        storage_key
                    )
                except Exception:
                    pass

                raise GoogleDriveImportError(
                    "Google Drive file could not be stored."
                )

        return {
            "source_type": "google_drive",
            "source_file_id": str(file_id),
            "original_filename": original_filename,
            "source_format": source_format,
            "content_type": content_type,
            "size_bytes": size_bytes,
            "sha256": checksum_sha256,
            "storage_key": storage_key,
            "storage_reference": storage_reference,
        }

    except GoogleDriveImportError:
        raise

    except (
        httpx.TimeoutException,
        httpx.NetworkError,
        httpx.RemoteProtocolError,
    ) as exc:
        raise GoogleDriveImportError(
            "Google Drive transfer was interrupted."
        ) from exc

    except StorageError as exc:
        raise GoogleDriveImportError(
            "Google Drive file failed storage validation."
        ) from exc

    finally:
        if owns_client:
            await client.aclose()


async def retrieve_store_and_queue_drive_file(
    *,
    database_session,
    file_id: str,
    access_token: str,
    storage_service: StorageBackend,
    subject: str,
    scope_reader,
    validation_config: dict[str, Any] | None = None,
    schema_configuration_version_id=None,
    target_profile_version_id=None,
    client: httpx.AsyncClient | None = None,
):
    """
    Retrieve one authorized Drive file, store the verified bytes,
    then reuse the normal scoped ingestion path.

    The Google authorization value is never passed to the ingestion
    job and is never included in returned metadata.
    """

    from app.services.async_upload_service import (
        create_and_queue_ingestion_scoped,
    )

    drive_metadata = await retrieve_and_store_drive_file(
        file_id=file_id,
        access_token=access_token,
        storage_service=storage_service,
        client=client,
    )

    try:
        queue_result = await create_and_queue_ingestion_scoped(
            database_session=database_session,
            original_filename=drive_metadata[
                "original_filename"
            ],
            stored_filename=drive_metadata[
                "storage_reference"
            ],
            file_size=int(
                drive_metadata["size_bytes"]
            ),
            checksum_sha256=str(
                drive_metadata["sha256"]
            ),
            subject=subject,
            scope_reader=scope_reader,
            validation_config=validation_config,
            schema_configuration_version_id=(
                schema_configuration_version_id
            ),
            storage_service=storage_service,
            target_profile_version_id=(
                target_profile_version_id
            ),
        )

    except BaseException:
        # create_and_queue_ingestion_scoped normally owns cleanup
        # once the raw object has been handed to it.
        raise

    return {
        "job_id": queue_result.job_id,
        "status": queue_result.status,
        "duplicate": queue_result.duplicate,
        "source_type": "google_drive",
        "google_drive_file_id": str(file_id),
        "original_filename": drive_metadata[
            "original_filename"
        ],
        "source_format": drive_metadata[
            "source_format"
        ],
        "size_bytes": drive_metadata[
            "size_bytes"
        ],
        "sha256": drive_metadata["sha256"],
        "storage_reference": drive_metadata[
            "storage_reference"
        ],
    }
