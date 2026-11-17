from __future__ import annotations

from tempfile import SpooledTemporaryFile
from typing import Any

import httpx

from app.services.file_security import (
    FileSecurityError,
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

    def __init__(
        self,
        message: str,
        *,
        error_code: str = "DOWNLOAD_TEMPORARY_FAILURE",
        intake_status: str = "retrieval_failed",
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.intake_status = intake_status


def _drive_error_for_status(status_code: int) -> GoogleDriveImportError:
    if status_code == 401:
        return GoogleDriveImportError(
            "Google authorization expired or is invalid.",
            error_code="AUTH_EXPIRED",
        )

    if status_code == 403:
        return GoogleDriveImportError(
            "Google Drive file access was denied.",
            error_code="FILE_ACCESS_DENIED",
        )

    if status_code == 404:
        return GoogleDriveImportError(
            "Google Drive file was not found or is unavailable.",
            error_code="FILE_NOT_FOUND",
        )

    return GoogleDriveImportError(
        "Google Drive retrieval failed.",
        error_code="DOWNLOAD_TEMPORARY_FAILURE",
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
            max_size=DOWNLOAD_CHUNK_SIZE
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
            except Exception:  # noqa: BLE001
                try:
                    storage_service.delete_object(
                        storage_key
                    )
                except Exception:  # noqa: BLE001, S110
                    pass

                raise GoogleDriveImportError(
                    "Google Drive file could not be stored.",
                    error_code="DRIVE_STORAGE_FAILED",
                    intake_status="storage_failed",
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
    submission_file_id: str,
    principal,
    access_token: str,
    storage_service: StorageBackend,
    scope_reader,
    validation_config: dict[str, Any] | None = None,
    client: httpx.AsyncClient | None = None,
):
    """
    Authorize one persisted Drive intake item before retrieval,
    then store verified bytes and queue or reuse ingestion.

    The Drive ID and pinned schema/profile versions are loaded
    from the authorized persisted submission-file result.

    Google authorization values are never persisted.
    """

    from app.services.async_upload_service import (
        create_and_queue_ingestion_scoped,
    )
    from app.services.ingestion_submission_file_service import (
        get_authorized_drive_submission_file,
        mark_submission_file_failure,
    )

    # Authorization and persisted-state lookup MUST happen before
    # any Google request, storage call, or ingestion queue work.
    submission_file = (
        get_authorized_drive_submission_file(
            database_session=database_session,
            submission_file_id=submission_file_id,
            principal=principal,
        )
    )

    # Repeated import of an already-linked submission item must
    # preserve the original asset/job relationship and must not
    # retrieve or queue the Drive file again.
    if (
        submission_file.file_asset_id is not None
        and submission_file.ingestion_job_id is not None
    ):
        return {
            "upload_item_id": str(submission_file.id),
            "job_id": str(submission_file.ingestion_job_id),
            "file_asset_id": submission_file.file_asset_id,
            "status": submission_file.intake_status,
            "duplicate": True,
            "source": "google_drive",
            "drive_file_id": str(submission_file.drive_file_id),
        }

    drive_file_id = str(
        submission_file.drive_file_id
    )

    schema_configuration_version_id = (
        submission_file.schema_configuration_version_id
    )

    target_profile_version_id = (
        submission_file.target_profile_version_id
    )

    try:
        drive_metadata = await retrieve_and_store_drive_file(
            file_id=drive_file_id,
            access_token=access_token,
            storage_service=storage_service,
            client=client,
        )

        submission_file.original_filename = drive_metadata["original_filename"][:255]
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
            subject=principal.sub,
            scope_reader=scope_reader,
            validation_config=validation_config,
            schema_configuration_version_id=(
                schema_configuration_version_id
            ),
            storage_service=storage_service,
            target_profile_version_id=(
                target_profile_version_id
            ),
            submission_file=submission_file,
        )

        return {
            "upload_item_id": str(
                submission_file.id
            ),
            "job_id": queue_result.job_id,
            "file_asset_id": (
                submission_file.file_asset_id
            ),
            "status": queue_result.status,
            "duplicate": queue_result.duplicate,
            "source": "google_drive",
            "drive_file_id": drive_file_id,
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

    except GoogleDriveImportError as error:
        mark_submission_file_failure(
            database_session=database_session,
            submission_file_id=submission_file_id,
            intake_status=error.intake_status,
            error_code=error.error_code,
        )
        raise

    except FileSecurityError:
        mark_submission_file_failure(
            database_session=database_session,
            submission_file_id=submission_file_id,
            intake_status="failed",
            error_code="INVALID_FILE_CONFIGURATION",
        )
        raise
