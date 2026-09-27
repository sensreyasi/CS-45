import asyncio
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import delete

from app.database.connection import SessionLocal
from app.models.database_models import Dataset
from app.services.database_service import (
    create_dataset,
)
from app.services.provenance_service import (
    create_dataset_version,
)
from app.services.upload_lock_service import (
    PostgresScopedUploadLock,
    build_identical_upload_lock_key,
)


def checksum(value: str) -> str:
    return sha256(
        value.encode("utf-8")
    ).hexdigest()


def test_lock_key_includes_authorised_scope():
    same_content = checksum(
        "identical-content"
    )

    viewer_a_key = (
        build_identical_upload_lock_key(
            "viewer-a-sub",
            "Scientific Dataset",
            same_content,
        )
    )

    viewer_a_normalised_key = (
        build_identical_upload_lock_key(
            "viewer-a-sub",
            " scientific   dataset ",
            same_content.upper(),
        )
    )

    viewer_b_key = (
        build_identical_upload_lock_key(
            "viewer-b-sub",
            "Scientific Dataset",
            same_content,
        )
    )

    assert (
        viewer_a_key
        == viewer_a_normalised_key
    )

    assert viewer_a_key != viewer_b_key


def test_changed_content_uses_different_lock():
    first_key = (
        build_identical_upload_lock_key(
            "viewer-a-sub",
            "Scientific Dataset",
            checksum("version-one"),
        )
    )

    second_key = (
        build_identical_upload_lock_key(
            "viewer-a-sub",
            "Scientific Dataset",
            checksum("version-two"),
        )
    )

    assert first_key != second_key


def test_same_scope_identical_uploads_serialize_postgres():
    async def scenario():
        first_session = SessionLocal()
        second_session = SessionLocal()

        first_lock = None
        second_lock = None

        try:
            identical_checksum = checksum(
                "simultaneous-content"
            )

            dataset_name = (
                f"w8-concurrent-{uuid4().hex}"
            )

            first_lock = PostgresScopedUploadLock(
                database_session=first_session,
                subject="viewer-a-sub",
                dataset_name=dataset_name,
                checksum_sha256=(
                    identical_checksum
                ),
            )

            second_lock = PostgresScopedUploadLock(
                database_session=second_session,
                subject="viewer-a-sub",
                dataset_name=dataset_name,
                checksum_sha256=(
                    identical_checksum
                ),
            )

            await first_lock.acquire()

            second_acquired = asyncio.Event()

            async def acquire_second():
                await second_lock.acquire()
                second_acquired.set()

            second_task = asyncio.create_task(
                acquire_second()
            )

            # The second identical request must be
            # waiting on the same PostgreSQL lock.
            await asyncio.sleep(0.15)

            assert (
                second_acquired.is_set()
                is False
            )

            first_lock.release()
            first_lock = None

            await asyncio.wait_for(
                second_task,
                timeout=2,
            )

            assert second_acquired.is_set()

        finally:
            if first_lock is not None:
                first_lock.release()

            if second_lock is not None:
                second_lock.release()

            first_session.close()
            second_session.close()

    asyncio.run(scenario())


def test_different_scopes_do_not_share_lock_postgres():
    async def scenario():
        first_session = SessionLocal()
        second_session = SessionLocal()

        first_lock = None
        second_lock = None

        try:
            identical_checksum = checksum(
                "cross-scope-content"
            )

            dataset_name = (
                f"w8-cross-scope-{uuid4().hex}"
            )

            first_lock = PostgresScopedUploadLock(
                database_session=first_session,
                subject="viewer-a-sub",
                dataset_name=dataset_name,
                checksum_sha256=(
                    identical_checksum
                ),
            )

            second_lock = PostgresScopedUploadLock(
                database_session=second_session,
                subject="viewer-b-sub",
                dataset_name=dataset_name,
                checksum_sha256=(
                    identical_checksum
                ),
            )

            await first_lock.acquire()

            # Different identity scope means a
            # different advisory-lock key, so B
            # must not wait for A.
            await asyncio.wait_for(
                second_lock.acquire(),
                timeout=1,
            )

            assert first_lock.acquired
            assert second_lock.acquired

        finally:
            if first_lock is not None:
                first_lock.release()

            if second_lock is not None:
                second_lock.release()

            first_session.close()
            second_session.close()

    asyncio.run(scenario())


def test_changed_content_creates_new_dataset_version_postgres():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset = create_dataset(
            database_session=database_session,
            name=(
                f"w8-version-{uuid4().hex}"
            ),
        )

        dataset_id = dataset.id

        first_version = create_dataset_version(
            database_session=database_session,
            dataset_id=dataset.id,
            checksum_sha256=checksum(
                "version-one"
            ),
        )

        second_version = create_dataset_version(
            database_session=database_session,
            dataset_id=dataset.id,
            checksum_sha256=checksum(
                "version-two"
            ),
        )

        assert first_version.id != second_version.id

        assert first_version.dataset_id == dataset.id
        assert second_version.dataset_id == dataset.id

        assert first_version.version_number == 1
        assert second_version.version_number == 2

        assert (
            first_version.checksum_sha256
            != second_version.checksum_sha256
        )

    finally:
        database_session.rollback()

        if dataset_id is not None:
            database_session.execute(
                delete(Dataset).where(
                    Dataset.id == dataset_id
                )
            )

            database_session.commit()

        database_session.close()
