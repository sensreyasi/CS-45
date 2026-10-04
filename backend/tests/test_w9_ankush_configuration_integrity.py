from uuid import uuid4

from app.services.dataset_scoped_duplicate_service import (
    configuration_versions_are_compatible,
)


def test_same_configuration_version_is_compatible():
    version_id = uuid4()

    assert configuration_versions_are_compatible(
        selected_version_id=version_id,
        existing_version_id=version_id,
    )


def test_different_configuration_versions_are_not_compatible():
    assert not configuration_versions_are_compatible(
        selected_version_id=uuid4(),
        existing_version_id=uuid4(),
    )


def test_legacy_uploads_without_configuration_are_compatible():
    assert configuration_versions_are_compatible(
        selected_version_id=None,
        existing_version_id=None,
    )


def test_configured_upload_does_not_reuse_legacy_result():
    assert not configuration_versions_are_compatible(
        selected_version_id=uuid4(),
        existing_version_id=None,
    )


def test_legacy_upload_does_not_reuse_configured_result():
    assert not configuration_versions_are_compatible(
        selected_version_id=None,
        existing_version_id=uuid4(),
    )


def test_uuid_version_matches_stored_string_version():
    version_id = uuid4()

    assert configuration_versions_are_compatible(
        selected_version_id=version_id,
        existing_version_id=str(version_id),
    )


def test_different_stored_string_version_is_not_compatible():
    assert not configuration_versions_are_compatible(
        selected_version_id=uuid4(),
        existing_version_id=str(uuid4()),
    )


def test_raw_checksum_is_based_only_on_file_bytes():
    from app.services.file_security import calculate_sha256

    content = (
        b'{"variant_id":"rs-week9-checksum",'
        b'"chromosome":"1","position":100}'
    )

    first_checksum = calculate_sha256(content)
    second_checksum = calculate_sha256(content)

    assert first_checksum == second_checksum

    import hashlib

    assert first_checksum == hashlib.sha256(
        content
    ).hexdigest()
