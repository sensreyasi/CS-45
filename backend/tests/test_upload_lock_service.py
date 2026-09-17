import asyncio
from hashlib import sha256
from uuid import uuid4

from app.database.connection import SessionLocal
from app.services.upload_lock_service import (
    PostgresIdenticalUploadLock,
    build_identical_upload_lock_key,
)


def checksum(value: str) -> str:
    return sha256(
        value.encode("utf-8")
    ).hexdigest()


def test_identical_upload_lock_key_is_deterministic():
    first = build_identical_upload_lock_key(
        "Cancer   Variants",
        checksum("same-file"),
    )

    second = build_identical_upload_lock_key(
        " cancer variants ",
        checksum("same-file").upper(),
    )

    assert first == second


def test_different_content_has_different_lock_key():
    dataset_name = "Cancer Variants"

    first = build_identical_upload_lock_key(
        dataset_name,
        checksum("version-one"),
    )

    second = build_identical_upload_lock_key(
        dataset_name,
        checksum("version-two"),
    )

    assert first != second


def test_second_identical_upload_waits_for_first():
    async def run_test():
        dataset_name = (
            f"concurrency-{uuid4()}"
        )

        file_checksum = checksum(
            "identical-file"
        )

        with SessionLocal() as first_session:
            with SessionLocal() as second_session:
                first_lock = (
                    PostgresIdenticalUploadLock(
                        first_session,
                        dataset_name,
                        file_checksum,
                    )
                )

                second_lock = (
                    PostgresIdenticalUploadLock(
                        second_session,
                        dataset_name,
                        file_checksum,
                    )
                )

                second_acquired = asyncio.Event()

                await first_lock.acquire()

                async def acquire_second():
                    await second_lock.acquire()
                    second_acquired.set()

                task = asyncio.create_task(
                    acquire_second()
                )

                try:
                    # Give request 2 enough time to
                    # attempt the same advisory lock.
                    await asyncio.sleep(0.15)

                    assert (
                        second_acquired.is_set()
                        is False
                    )

                    # Request 1 finishes.
                    first_lock.release()

                    # Request 2 should now obtain
                    # exactly the same lock.
                    await asyncio.wait_for(
                        second_acquired.wait(),
                        timeout=2,
                    )

                    assert (
                        second_acquired.is_set()
                        is True
                    )

                finally:
                    if first_lock.acquired:
                        first_lock.release()

                    if second_lock.acquired:
                        second_lock.release()

                    await task

    asyncio.run(run_test())
