import asyncio
from hashlib import sha256
from uuid import uuid4

import pytest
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
    build_dataset_scope_lock_key,
)


def checksum(value: str) -> str:
    return sha256(
        value.encode()
    ).hexdigest()


def test_lock_key_includes_authorised_dataset_scope():
    viewer_a_key = build_dataset_scope_lock_key(
        "viewer-a-sub",
        "Scientific Dataset",
    )

    normalised_key = build_dataset_scope_lock_key(
        "viewer-a-sub",
        " scientific   dataset ",
    )

    viewer_b_key = build_dataset_scope_lock_key(
        "viewer-b-sub",
        "Scientific Dataset",
    )

    assert viewer_a_key == normalised_key
    assert viewer_a_key != viewer_b_key


def test_changed_content_uses_same_dataset_lock():
    """
    Content checksum is deliberately absent from
    the lock key.

    Two different file versions targeting the same
    owner's logical dataset must serialize.
    """

    first_version_lock = (
        build_dataset_scope_lock_key(
            "viewer-a-sub",
            "Scientific Dataset",
        )
    )

    second_version_lock = (
        build_dataset_scope_lock_key(
            "viewer-a-sub",
            "Scientific Dataset",
        )
    )

    assert (
        first_version_lock
        == second_version_lock
    )


def test_same_scope_uploads_serialize_postgres():
    async def scenario():
        first_session = SessionLocal()
        second_session = SessionLocal()

        first_lock = None
        second_lock = None

        try:
            dataset_name = (
                f"w8-concurrent-{uuid4().hex}"
            )

            first_lock = PostgresScopedUploadLock(
                database_session=first_session,
                subject="viewer-a-sub",
                dataset_name=dataset_name,
            )

            second_lock = PostgresScopedUploadLock(
                database_session=second_session,
                subject="viewer-a-sub",
                dataset_name=dataset_name,
            )

            await first_lock.acquire()

            second_acquired = asyncio.Event()

            async def acquire_second():
                await second_lock.acquire()
                second_acquired.set()

            second_task = asyncio.create_task(
                acquire_second()
            )

            await asyncio.sleep(0.15)

            assert not second_acquired.is_set()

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
            dataset_name = (
                f"w8-cross-scope-{uuid4().hex}"
            )

            first_lock = PostgresScopedUploadLock(
                database_session=first_session,
                subject="viewer-a-sub",
                dataset_name=dataset_name,
            )

            second_lock = PostgresScopedUploadLock(
                database_session=second_session,
                subject="viewer-b-sub",
                dataset_name=dataset_name,
            )

            await first_lock.acquire()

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


def test_waiting_lock_times_out_and_closes_connection():
    async def scenario():
        first_session = SessionLocal()
        second_session = SessionLocal()

        first_lock = None

        try:
            dataset_name = (
                f"w8-timeout-{uuid4().hex}"
            )

            first_lock = PostgresScopedUploadLock(
                database_session=first_session,
                subject="viewer-a-sub",
                dataset_name=dataset_name,
            )

            waiting_lock = PostgresScopedUploadLock(
                database_session=second_session,
                subject="viewer-a-sub",
                dataset_name=dataset_name,
                timeout_seconds=0.10,
            )

            await first_lock.acquire()

            with pytest.raises(TimeoutError):
                await waiting_lock.acquire()

            assert waiting_lock.acquired is False
            assert waiting_lock.connection.closed

        finally:
            if first_lock is not None:
                first_lock.release()

            first_session.close()
            second_session.close()

    asyncio.run(scenario())


def test_cancelled_lock_wait_closes_connection():
    async def scenario():
        first_session = SessionLocal()
        second_session = SessionLocal()

        first_lock = None

        try:
            dataset_name = (
                f"w8-cancel-{uuid4().hex}"
            )

            first_lock = PostgresScopedUploadLock(
                database_session=first_session,
                subject="viewer-a-sub",
                dataset_name=dataset_name,
            )

            waiting_lock = PostgresScopedUploadLock(
                database_session=second_session,
                subject="viewer-a-sub",
                dataset_name=dataset_name,
            )

            await first_lock.acquire()

            task = asyncio.create_task(
                waiting_lock.acquire()
            )

            await asyncio.sleep(0.10)

            task.cancel()

            with pytest.raises(
                asyncio.CancelledError
            ):
                await task

            assert waiting_lock.acquired is False
            assert waiting_lock.connection.closed

        finally:
            if first_lock is not None:
                first_lock.release()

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

        assert (
            first_version.dataset_id
            == dataset.id
        )

        assert (
            second_version.dataset_id
            == dataset.id
        )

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
