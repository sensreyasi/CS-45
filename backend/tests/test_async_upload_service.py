from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

import pytest

from app.schemas.validation_config import (
    default_scientific_validation_config,
)
from app.services.async_upload_service import (
    _get_source_format,
    create_and_queue_ingestion,
)


@pytest.mark.parametrize(
    (
        "filename",
        "expected_format",
    ),
    [
        ("sample.csv", "csv"),
        ("sample.tsv", "tsv"),
        ("sample.json", "json"),
        ("sample.ndjson", "ndjson"),
    ],
)
def test_get_source_format(
    filename,
    expected_format,
):
    assert (
        _get_source_format(filename)
        == expected_format
    )


def test_get_source_format_rejects_unsupported_file():
    with pytest.raises(
        ValueError,
        match=(
            "Unsupported ingestion source format"
        ),
    ):
        _get_source_format(
            "sample.txt"
        )


def test_create_and_queue_ingestion_records_provenance():
    database_session = Mock()
    database_session.scalars.return_value.first.return_value = None

    expected_validation_config = (
        default_scientific_validation_config()
        .model_dump(mode="json")
    )

    schema_version_id = uuid4()

    with patch(
        "app.services.async_upload_service."
        "_find_existing_dataset",
        return_value=None,
    ), patch(
        "app.services.async_upload_service."
        "_find_dataset_version",
        return_value=None,
    ), patch(
        "app.services.async_upload_service."
        "create_dataset",
        return_value=SimpleNamespace(
            id=10
        ),
    ) as create_dataset, patch(
        "app.services.async_upload_service."
        "create_file_asset",
        return_value=SimpleNamespace(
            id=20
        ),
    ) as create_file_asset, patch(
        "app.services.async_upload_service."
        "create_dataset_version",
        return_value=SimpleNamespace(
            id=30
        ),
    ) as create_dataset_version, patch(
        "app.services.async_upload_service."
        "attach_file_provenance",
    ) as attach_file_provenance, patch(
        "app.services.async_upload_service."
        "create_ingestion_job",
    ) as create_job, patch(
        "app.services.async_upload_service."
        "emit_schema_configuration_audit_event",
    ) as emit_schema_audit, patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay",
    ) as queue_task:
        result = create_and_queue_ingestion(
            database_session=database_session,
            original_filename="sample.json",
            stored_filename=(
                "raw/sample.json"
            ),
            file_size=123,
            checksum_sha256="a" * 64,
            schema_configuration_version_id=(
                schema_version_id
            ),
        )

    assert result.status == "queued"
    assert result.duplicate is False

    job_id = result.job_id

    create_dataset.assert_called_once_with(
        database_session=database_session,
        name="sample",
        description=(
            "Automatically created from "
            "an uploaded JSON file"
        ),
    )

    create_file_asset.assert_called_once_with(
        database_session=database_session,
        dataset_id=10,
        original_filename="sample.json",
        stored_filename="raw/sample.json",
        file_size=123,
        checksum_sha256="a" * 64,
    )

    create_dataset_version.assert_called_once_with(
        database_session=database_session,
        dataset_id=10,
        checksum_sha256="a" * 64,
    )

    attach_file_provenance.assert_called_once_with(
        database_session=database_session,
        file_id=20,
        dataset_version_id=30,
        source_format="json",
        parser_version="json-v1",
        storage_reference="raw/sample.json",
    )

    create_job.assert_called_once_with(
        database_session=database_session,
        job_id=job_id,
        file_id=20,
        status="queued",
        validation_config=(
            expected_validation_config
        ),
        schema_configuration_version_id=(
            schema_version_id
        ),
    )

    queue_task.assert_called_once_with(
        job_id
    )

    emit_schema_audit.assert_called_once_with(
        database_session=database_session,
        action="SCHEMA_CONFIGURATION_SELECTED",
        actor=None,
        configuration_version_id=(
            schema_version_id
        ),
        job_id=job_id,
        event_details={
            "source_format": "json",
        },
    )


def test_queue_failure_marks_job_failed():
    database_session = Mock()

    with patch(
        "app.services.async_upload_service."
        "_find_existing_dataset",
        return_value=None,
    ), patch(
        "app.services.async_upload_service."
        "_find_dataset_version",
        return_value=None,
    ), patch(
        "app.services.async_upload_service."
        "create_dataset",
        return_value=SimpleNamespace(
            id=10
        ),
    ), patch(
        "app.services.async_upload_service."
        "create_file_asset",
        return_value=SimpleNamespace(
            id=20
        ),
    ), patch(
        "app.services.async_upload_service."
        "create_dataset_version",
        return_value=SimpleNamespace(
            id=30
        ),
    ), patch(
        "app.services.async_upload_service."
        "attach_file_provenance",
    ), patch(
        "app.services.async_upload_service."
        "create_ingestion_job",
    ), patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay",
        side_effect=RuntimeError(
            "broker unavailable"
        ),
    ), patch(
        "app.services.async_upload_service."
        "fail_job",
    ) as fail_job, pytest.raises(
        RuntimeError,
        match="broker unavailable",
    ):
        create_and_queue_ingestion(
            database_session=(
                database_session
            ),
            original_filename=(
                "sample.ndjson"
            ),
            stored_filename=(
                "raw/sample.ndjson"
            ),
            file_size=123,
            checksum_sha256="a" * 64,
        )

    fail_job.assert_called_once()

    assert (
        fail_job.call_args.kwargs[
            "error_message"
        ]
        == "Queue submission failed"
    )


def test_duplicate_upload_reuses_completed_job():
    database_session = Mock()
    storage_service = Mock()

    existing_dataset = SimpleNamespace(
        id=10
    )

    existing_job = SimpleNamespace(
        job_id=(
            "11111111-1111-1111-1111-111111111111"
        ),
        status="completed",
    )

    with patch(
        "app.services.async_upload_service."
        "_find_existing_dataset",
        return_value=existing_dataset,
    ), patch(
        "app.services.async_upload_service."
        "_find_completed_duplicate_job",
        return_value=existing_job,
    ), patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay",
    ) as queue_task:
        result = create_and_queue_ingestion(
            database_session=database_session,
            original_filename="sample.json",
            stored_filename="raw/new-upload.json",
            file_size=123,
            checksum_sha256="a" * 64,
            storage_service=storage_service,
        )

    assert result.job_id == str(
        existing_job.job_id
    )
    assert result.status == "completed"
    assert result.duplicate is True

    storage_service.delete_object.assert_called_once_with(
        "raw/new-upload.json"
    )

    queue_task.assert_not_called()



def test_authenticated_subject_becomes_dataset_owner():
    database_session = Mock()
    scope_reader = Mock()
    schema_version_id = uuid4()

    with patch(
        "app.services.async_upload_service."
        "find_reusable_duplicate_in_owner_scope",
        return_value=SimpleNamespace(
            dataset=None,
            completed_job=None,
        ),
    ) as find_duplicate, patch(
        "app.services.async_upload_service."
        "_find_existing_dataset",
        return_value=None,
    ), patch(
        "app.services.async_upload_service."
        "_find_dataset_version",
        return_value=None,
    ), patch(
        "app.services.async_upload_service."
        "create_dataset",
        return_value=SimpleNamespace(
            id=10
        ),
    ) as create_dataset, patch(
        "app.services.async_upload_service."
        "create_file_asset",
        return_value=SimpleNamespace(
            id=20
        ),
    ), patch(
        "app.services.async_upload_service."
        "create_dataset_version",
        return_value=SimpleNamespace(
            id=30
        ),
    ), patch(
        "app.services.async_upload_service."
        "attach_file_provenance",
    ), patch(
        "app.services.async_upload_service."
        "create_ingestion_job",
    ), patch(
        "app.services.async_upload_service."
        "process_ingestion_job.delay",
    ):
        create_and_queue_ingestion(
            database_session=database_session,
            original_filename="sample.json",
            stored_filename="raw/sample.json",
            file_size=123,
            checksum_sha256="a" * 64,
            subject="w8-test-admin-01",
            scope_reader=scope_reader,
            schema_configuration_version_id=(
                schema_version_id
            ),
        )

    find_duplicate.assert_called_once_with(
        database_session=database_session,
        dataset_name="sample",
        checksum_sha256="a" * 64,
        subject="w8-test-admin-01",
        scope_reader=scope_reader,
        schema_configuration_version_id=(
            schema_version_id
        ),
    )

    create_dataset.assert_called_once_with(
        database_session=database_session,
        name="sample",
        description=(
            "Automatically created from "
            "an uploaded JSON file"
        ),
        owner_sub="w8-test-admin-01",
    )


def test_upload_with_target_profile_bypasses_legacy_duplicate_lookup():
    profile_version_id = uuid4()
    existing_job = SimpleNamespace(
        job_id="11111111-1111-1111-1111-111111111111",
        status="completed",
    )
    service = "app.services.async_upload_service."

    with (
        patch(service + "_find_existing_dataset", return_value=SimpleNamespace(id=10)),
        patch(service + "_find_completed_duplicate_job", return_value=existing_job) as legacy_lookup,
        patch(service + "_find_dataset_version", return_value=None),
        patch(service + "create_file_asset", return_value=SimpleNamespace(id=20)),
        patch(service + "create_dataset_version", return_value=SimpleNamespace(id=30)),
        patch(service + "attach_file_provenance"),
        patch(service + "create_ingestion_job") as create_job,
        patch(service + "process_ingestion_job.delay") as queue_task,
        patch(service + "emit_ingestion_audit_event"),
    ):
        result = create_and_queue_ingestion(
            database_session=Mock(),
            original_filename="sample.json",
            stored_filename="raw/new-upload.json",
            file_size=123,
            checksum_sha256="a" * 64,
            storage_service=Mock(),
            target_profile_version_id=profile_version_id,
        )

    legacy_lookup.assert_not_called()
    assert result.duplicate is False
    assert result.job_id != existing_job.job_id
    assert create_job.call_args.kwargs["target_profile_version_id"] == profile_version_id
    queue_task.assert_called_once()

@pytest.mark.parametrize("commit_fails", [True, False])
def test_submission_link_is_committed_before_queue_dispatch(commit_fails):
    service = "app.services.async_upload_service."
    database_session = Mock()
    database_session.get.return_value = SimpleNamespace(id=20)
    database_session.scalars.return_value.first.return_value = None

    submission_file = SimpleNamespace(
        file_asset_id=None,
        ingestion_job_id=None,
        intake_status="pending",
        error_code=None,
    )
    committed_links = []

    def commit_job_and_link():
        if commit_fails:
            raise RuntimeError("job and link commit failed")

        committed_links.append(
            (submission_file.file_asset_id, submission_file.ingestion_job_id)
        )

    def fail_dispatch(job_id):
        assert committed_links == [(20, job_id)]
        raise ConnectionError("broker unavailable")

    database_session.commit.side_effect = commit_job_and_link

    with (
        patch(service + "_find_existing_dataset", return_value=None),
        patch(service + "_find_dataset_version", return_value=None),
        patch(service + "create_dataset", return_value=SimpleNamespace(id=10)),
        patch(service + "create_file_asset", return_value=SimpleNamespace(id=20)),
        patch(
            service + "create_dataset_version",
            return_value=SimpleNamespace(id=30),
        ),
        patch(service + "attach_file_provenance"),
        patch(service + "_cleanup_created_metadata"),
        patch(service + "fail_job") as mark_failed,
        patch(
            service + "process_ingestion_job.delay",
            side_effect=fail_dispatch,
        ) as dispatch,
    ):
        upload_args = {
            "database_session": database_session,
            "original_filename": "sample.csv",
            "stored_filename": "raw/sample.csv",
            "file_size": 123,
            "checksum_sha256": "a" * 64,
            "submission_file": submission_file,
        }

        if commit_fails:
            with pytest.raises(RuntimeError, match="job and link commit failed"):
                create_and_queue_ingestion(**upload_args)

            database_session.rollback.assert_called_once()
            dispatch.assert_not_called()
            mark_failed.assert_not_called()
        else:
            result = create_and_queue_ingestion(**upload_args)

            assert result.status == "failed"
            assert submission_file.ingestion_job_id == result.job_id
            assert submission_file.file_asset_id == 20
            assert submission_file.intake_status == "linked"
            dispatch.assert_called_once_with(result.job_id)
            mark_failed.assert_called_once_with(
                database_session=database_session,
                job_id=result.job_id,
                error_message="Queue submission failed",
            )
