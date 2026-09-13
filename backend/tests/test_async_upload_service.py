from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from app.services.async_upload_service import (
    create_and_queue_ingestion,
)


def test_create_and_queue_ingestion_queues_only_job_id():
    database_session = Mock()

    with patch(
        "app.services.async_upload_service.create_dataset",
        return_value=SimpleNamespace(id=10),
    ) as create_dataset, patch(
        "app.services.async_upload_service.create_file_asset",
        return_value=SimpleNamespace(id=20),
    ) as create_file_asset, patch(
        "app.services.async_upload_service.create_ingestion_job",
    ) as create_job, patch(
        "app.services.async_upload_service.process_ingestion_job.delay",
    ) as queue_task:
        job_id = create_and_queue_ingestion(
            database_session=database_session,
            original_filename="sample.csv",
            stored_filename="raw/sample.csv",
            file_size=123,
            checksum_sha256="a" * 64,
        )

    create_dataset.assert_called_once()
    create_file_asset.assert_called_once()

    create_job.assert_called_once_with(
        database_session=database_session,
        job_id=job_id,
        file_id=20,
        status="received",
    )

    queue_task.assert_called_once_with(job_id)


def test_queue_failure_marks_job_failed():
    database_session = Mock()

    with patch(
        "app.services.async_upload_service.create_dataset",
        return_value=SimpleNamespace(id=10),
    ), patch(
        "app.services.async_upload_service.create_file_asset",
        return_value=SimpleNamespace(id=20),
    ), patch(
        "app.services.async_upload_service.create_ingestion_job",
    ), patch(
        "app.services.async_upload_service.process_ingestion_job.delay",
        side_effect=RuntimeError("broker unavailable"),
    ), patch(
        "app.services.async_upload_service.fail_job",
    ) as fail_job:
        with pytest.raises(RuntimeError):
            create_and_queue_ingestion(
                database_session=database_session,
                original_filename="sample.csv",
                stored_filename="raw/sample.csv",
                file_size=123,
                checksum_sha256="a" * 64,
            )

    fail_job.assert_called_once()

    assert (
        fail_job.call_args.kwargs["error_message"]
        == "Queue submission failed"
    )