import json
import logging
from typing import Any, BinaryIO

from app.services.secure_intake_service import (
    StorageBackend,
)
from app.services.storage_service import (
    generate_result_storage_key,
)

logger = logging.getLogger(__name__)

def _write_ndjson_record(
    output_stream: BinaryIO,
    record: dict[str, Any],
) -> None:
    """Write one JSON object as one UTF-8 NDJSON line."""

    try:
        encoded_record = (
            json.dumps(
                record,
                ensure_ascii=False,
                separators=(",", ":"),
            )
            + "\n"
        ).encode("utf-8")

    except (
        TypeError,
        ValueError,
    ) as exc:
        raise ValueError(
            "Result record must be JSON serializable."
        ) from exc

    output_stream.write(
        encoded_record
    )


def append_result_batch(
    accepted_output: BinaryIO,
    rejected_output: BinaryIO,
    accepted_records: list[dict[str, Any]],
    rejected_records: list[dict[str, Any]],
) -> None:
    """
    Append one processed batch to accepted and rejected
    NDJSON streams without collecting the complete job
    output in memory.
    """

    if not isinstance(
        accepted_records,
        list,
    ):
        raise TypeError(
            "accepted_records must be a list"
        )

    if not isinstance(
        rejected_records,
        list,
    ):
        raise TypeError(
            "rejected_records must be a list"
        )

    for record in accepted_records:
        if not isinstance(record, dict):
            raise TypeError(
                "Each accepted result must be a dictionary"
            )

        _write_ndjson_record(
            accepted_output,
            record,
        )

    for record in rejected_records:
        if not isinstance(record, dict):
            raise TypeError(
                "Each rejected result must be a dictionary"
            )

        _write_ndjson_record(
            rejected_output,
            record,
        )


def store_result_streams(
    storage_service: StorageBackend,
    job_id: str,
    accepted_output: BinaryIO,
    rejected_output: BinaryIO,
) -> dict[str, str]:
    """
    Store accepted and rejected NDJSON result streams.

    If only one upload succeeds, remove it so that a
    failed operation does not leave an orphan object.
    """

    accepted_key = generate_result_storage_key(
        job_id,
        "accepted",
    )

    rejected_key = generate_result_storage_key(
        job_id,
        "rejected",
    )

    stored_keys: list[str] = []

    try:
        accepted_output.seek(0)

        storage_service.store_stream(
            accepted_output,
            accepted_key,
        )

        stored_keys.append(
            accepted_key
        )

        rejected_output.seek(0)

        storage_service.store_stream(
            rejected_output,
            rejected_key,
        )

        stored_keys.append(
            rejected_key
        )

    except Exception:
        for storage_key in reversed(
            stored_keys
        ):
            try:
                storage_service.delete_object(
                    storage_key
                )
            except Exception:
                # Preserve the original upload failure.
                logger.exception(
                    "Failed to remove partially stored result"
                )

        raise

    finally:
        accepted_output.seek(0)
        rejected_output.seek(0)

    return {
        "accepted_output_location": accepted_key,
        "rejected_output_location": rejected_key,
    }
