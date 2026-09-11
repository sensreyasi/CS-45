from hashlib import sha256
from uuid import uuid4

from sqlalchemy import delete

from app.database.connection import SessionLocal
from app.models.database_models import Dataset
from app.services.database_service import (
    create_dataset,
    create_file_asset,
)
from app.services.dataset_version_service import (
    decide_dataset_version,
)
from app.services.postgres_dataset_version_repository import (
    PostgresDatasetVersionRepository,
)


def checksum(value: str) -> str:
    return sha256(
        value.encode("utf-8")
    ).hexdigest()


def cleanup_dataset(
    database_session,
    dataset_ids,
):
    database_session.rollback()

    for dataset_id in dataset_ids:
        database_session.execute(
            delete(Dataset).where(
                Dataset.id == dataset_id
            )
        )

    database_session.commit()


def test_postgres_new_dataset_version_one():
    database_session = SessionLocal()

    try:
        repository = (
            PostgresDatasetVersionRepository(
                database_session
            )
        )

        dataset_name = (
            f"ankush-new-{uuid4()}"
        )

        result = decide_dataset_version(
            repository,
            dataset_name,
            checksum("first-file"),
        )

        assert result.action == "new_dataset"
        assert result.version == 1
        assert result.duplicate is False

    finally:
        database_session.close()


def test_postgres_same_checksum_duplicate():
    database_session = SessionLocal()
    dataset_ids = []

    try:
        dataset_name = (
            f"ankush-duplicate-{uuid4()}"
        )

        dataset = create_dataset(
            database_session,
            dataset_name,
        )

        dataset_ids.append(dataset.id)

        file_checksum = checksum(
            "same-file"
        )

        create_file_asset(
            database_session=database_session,
            dataset_id=dataset.id,
            original_filename="data.json",
            stored_filename="raw/data.json",
            file_size=100,
            checksum_sha256=file_checksum,
        )

        repository = (
            PostgresDatasetVersionRepository(
                database_session
            )
        )

        result = decide_dataset_version(
            repository,
            dataset_name,
            file_checksum,
        )

        assert result.action == "duplicate"
        assert result.version == 1
        assert result.duplicate is True

    finally:
        cleanup_dataset(
            database_session,
            dataset_ids,
        )
        database_session.close()


def test_postgres_new_checksum_version_two():
    database_session = SessionLocal()
    dataset_ids = []

    try:
        dataset_name = (
            f"ankush-version-{uuid4()}"
        )

        dataset = create_dataset(
            database_session,
            dataset_name,
        )

        dataset_ids.append(dataset.id)

        create_file_asset(
            database_session=database_session,
            dataset_id=dataset.id,
            original_filename="v1.json",
            stored_filename="raw/v1.json",
            file_size=100,
            checksum_sha256=checksum("version-one"),
        )

        repository = (
            PostgresDatasetVersionRepository(
                database_session
            )
        )

        result = decide_dataset_version(
            repository,
            dataset_name,
            checksum("version-two"),
        )

        assert result.action == "new_version"
        assert result.version == 2
        assert result.duplicate is False

    finally:
        cleanup_dataset(
            database_session,
            dataset_ids,
        )
        database_session.close()


def test_postgres_third_unique_file_version_three():
    database_session = SessionLocal()
    dataset_ids = []

    try:
        dataset_name = (
            f"ankush-version3-{uuid4()}"
        )

        dataset = create_dataset(
            database_session,
            dataset_name,
        )

        dataset_ids.append(dataset.id)

        create_file_asset(
            database_session=database_session,
            dataset_id=dataset.id,
            original_filename="v1.json",
            stored_filename="raw/v1.json",
            file_size=100,
            checksum_sha256=checksum("version-one"),
        )

        create_file_asset(
            database_session=database_session,
            dataset_id=dataset.id,
            original_filename="v2.json",
            stored_filename="raw/v2.json",
            file_size=100,
            checksum_sha256=checksum("version-two"),
        )

        repository = (
            PostgresDatasetVersionRepository(
                database_session
            )
        )

        result = decide_dataset_version(
            repository,
            dataset_name,
            checksum("version-three"),
        )

        assert result.action == "new_version"
        assert result.version == 3

    finally:
        cleanup_dataset(
            database_session,
            dataset_ids,
        )
        database_session.close()
