"""Tests for W8-02 dataset ownership and permission persistence."""

from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app.database.connection import SessionLocal
from app.models.database_models import (
    Dataset,
    DatasetPermission,
)
from app.services.database_service import (
    create_dataset,
    create_file_asset,
    create_ingestion_job,
)
from app.services.dataset_permission_service import (
    SqlAlchemyDatasetScopeReader,
    get_dataset_owner_sub,
    get_job_dataset_id,
    grant_dataset_read_permission,
    has_dataset_read_grant,
    revoke_dataset_read_permission,
)


def remove_dataset(
    database_session,
    dataset_id: int | None,
) -> None:
    """Remove a test dataset and its dependent records."""

    database_session.rollback()

    if dataset_id is not None:
        database_session.execute(
            delete(Dataset).where(
                Dataset.id == dataset_id
            )
        )
        database_session.commit()


def test_dataset_owner_subject_is_persisted():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset = create_dataset(
            database_session=database_session,
            name="W8 Owner Dataset",
            owner_sub="w8-test-viewer-a-01",
        )
        dataset_id = dataset.id

        assert dataset.owner == "w8-test-viewer-a-01"
        assert (
            get_dataset_owner_sub(
                database_session,
                dataset.id,
            )
            == "w8-test-viewer-a-01"
        )
    finally:
        remove_dataset(database_session, dataset_id)
        database_session.close()


def test_create_dataset_rejects_invalid_owner_subject():
    database_session = SessionLocal()

    try:
        with pytest.raises(
            ValueError,
            match="owner_sub cannot be empty",
        ):
            create_dataset(
                database_session=database_session,
                name="Invalid Owner Dataset",
                owner_sub="   ",
            )

        with pytest.raises(
            TypeError,
            match="owner_sub must be a string",
        ):
            create_dataset(
                database_session=database_session,
                name="Invalid Owner Dataset",
                owner_sub=None,
            )
    finally:
        database_session.rollback()
        database_session.close()


def test_grant_query_and_revoke_read_permission():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset = create_dataset(
            database_session=database_session,
            name="W8 Permission Dataset",
            owner_sub="w8-test-viewer-a-01",
        )
        dataset_id = dataset.id

        permission = grant_dataset_read_permission(
            database_session=database_session,
            dataset_id=dataset.id,
            subject="w8-test-viewer-b-01",
            granted_by="w8-test-admin-01",
        )

        assert permission.dataset_id == dataset.id
        assert permission.subject == "w8-test-viewer-b-01"
        assert permission.permission == "READ"
        assert permission.granted_by == "w8-test-admin-01"

        assert has_dataset_read_grant(
            database_session,
            dataset.id,
            "w8-test-viewer-b-01",
        )

        assert not has_dataset_read_grant(
            database_session,
            dataset.id,
            "unpermitted-viewer",
        )

        assert revoke_dataset_read_permission(
            database_session,
            dataset.id,
            "w8-test-viewer-b-01",
        )

        assert not has_dataset_read_grant(
            database_session,
            dataset.id,
            "w8-test-viewer-b-01",
        )

        assert not revoke_dataset_read_permission(
            database_session,
            dataset.id,
            "w8-test-viewer-b-01",
        )
    finally:
        remove_dataset(database_session, dataset_id)
        database_session.close()


def test_duplicate_grant_is_idempotent():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset = create_dataset(
            database_session=database_session,
            name="W8 Idempotent Grant Dataset",
            owner_sub="w8-test-viewer-a-01",
        )
        dataset_id = dataset.id

        first_permission = grant_dataset_read_permission(
            database_session,
            dataset.id,
            "w8-test-viewer-b-01",
            "w8-test-admin-01",
        )

        second_permission = grant_dataset_read_permission(
            database_session,
            dataset.id,
            "w8-test-viewer-b-01",
            "w8-test-admin-01",
        )

        permission_count = database_session.scalar(
            select(func.count(DatasetPermission.id)).where(
                DatasetPermission.dataset_id == dataset.id,
                DatasetPermission.subject
                == "w8-test-viewer-b-01",
                DatasetPermission.permission == "READ",
            )
        )

        assert first_permission.id == second_permission.id
        assert permission_count == 1
    finally:
        remove_dataset(database_session, dataset_id)
        database_session.close()


def test_database_constraint_prevents_duplicate_grants():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset = create_dataset(
            database_session=database_session,
            name="W8 Constraint Dataset",
            owner_sub="w8-test-viewer-a-01",
        )
        dataset_id = dataset.id

        first_permission = DatasetPermission(
            dataset_id=dataset.id,
            subject="w8-test-viewer-b-01",
            permission="READ",
            granted_by="w8-test-admin-01",
        )
        database_session.add(first_permission)
        database_session.commit()

        duplicate_permission = DatasetPermission(
            dataset_id=dataset.id,
            subject="w8-test-viewer-b-01",
            permission="READ",
            granted_by="w8-test-admin-01",
        )
        database_session.add(duplicate_permission)

        with pytest.raises(IntegrityError):
            database_session.commit()

        database_session.rollback()
    finally:
        remove_dataset(database_session, dataset_id)
        database_session.close()


def test_grant_requires_existing_dataset():
    database_session = SessionLocal()

    try:
        with pytest.raises(
            ValueError,
            match="does not exist",
        ):
            grant_dataset_read_permission(
                database_session,
                2147483647,
                "w8-test-viewer-b-01",
                "w8-test-admin-01",
            )
    finally:
        database_session.rollback()
        database_session.close()


def test_job_resolves_to_owning_dataset():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset = create_dataset(
            database_session=database_session,
            name="W8 Job Scope Dataset",
            owner_sub="w8-test-viewer-a-01",
        )
        dataset_id = dataset.id

        sample_content = b"variant_id,position\nrs1001,12345"

        file_asset = create_file_asset(
            database_session=database_session,
            dataset_id=dataset.id,
            original_filename="w8_scope.csv",
            stored_filename="w8_scope.csv",
            file_size=len(sample_content),
            checksum_sha256=sha256(
                sample_content
            ).hexdigest(),
        )

        job_id = str(uuid4())

        create_ingestion_job(
            database_session=database_session,
            job_id=job_id,
            file_id=file_asset.id,
        )

        assert (
            get_job_dataset_id(
                database_session,
                job_id,
            )
            == dataset.id
        )

        repository = SqlAlchemyDatasetScopeReader(
            database_session
        )

        assert (
            repository.get_dataset_owner_sub(dataset.id)
            == "w8-test-viewer-a-01"
        )
        assert repository.get_job_dataset_id(job_id) == dataset.id
    finally:
        remove_dataset(database_session, dataset_id)
        database_session.close()


def test_missing_job_returns_no_dataset_scope():
    database_session = SessionLocal()

    try:
        repository = SqlAlchemyDatasetScopeReader(
            database_session
        )

        assert (
            repository.get_job_dataset_id(str(uuid4()))
            is None
        )
    finally:
        database_session.close()
