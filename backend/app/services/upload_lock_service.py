import asyncio
from hashlib import sha256

from sqlalchemy import text
from sqlalchemy.orm import Session


LOCK_POLL_INTERVAL_SECONDS = 0.05


def build_identical_upload_lock_key(
    dataset_name: str,
    checksum_sha256: str,
) -> int:
    """
    Build one deterministic signed 64-bit PostgreSQL
    advisory-lock key for a logical dataset + checksum.

    Identical dataset/checksum pairs always generate
    the same lock key.
    """

    normalised_dataset = " ".join(
        dataset_name.strip().lower().split()
    )

    normalised_checksum = (
        checksum_sha256.strip().lower()
    )

    if not normalised_dataset:
        raise ValueError(
            "Dataset name cannot be empty."
        )

    if len(normalised_checksum) != 64:
        raise ValueError(
            "SHA-256 checksum must contain "
            "exactly 64 characters."
        )

    try:
        int(normalised_checksum, 16)
    except ValueError as exc:
        raise ValueError(
            "SHA-256 checksum must be hexadecimal."
        ) from exc

    material = (
        f"{normalised_dataset}\0"
        f"{normalised_checksum}"
    ).encode("utf-8")

    digest = sha256(material).digest()

    return int.from_bytes(
        digest[:8],
        byteorder="big",
        signed=True,
    )


class PostgresIdenticalUploadLock:
    """
    Session-level PostgreSQL advisory lock used to
    serialise identical uploads.

    A dedicated database connection is intentionally
    kept open for the complete lock lifetime.

    We use pg_try_advisory_lock() instead of the
    blocking pg_advisory_lock() so an async FastAPI
    request does not block the event loop while it
    waits for another upload to finish.
    """

    def __init__(
        self,
        database_session: Session,
        dataset_name: str,
        checksum_sha256: str,
    ):
        self.lock_key = (
            build_identical_upload_lock_key(
                dataset_name,
                checksum_sha256,
            )
        )

        bind = database_session.get_bind()

        engine = getattr(
            bind,
            "engine",
            bind,
        )

        self.connection = engine.connect()
        self.acquired = False

    async def acquire(self) -> None:
        while True:
            acquired = self.connection.execute(
                text(
                    "SELECT "
                    "pg_try_advisory_lock(:lock_key)"
                ),
                {
                    "lock_key": self.lock_key,
                },
            ).scalar_one()

            if bool(acquired):
                self.acquired = True
                return

            await asyncio.sleep(
                LOCK_POLL_INTERVAL_SECONDS
            )

    def release(self) -> None:
        try:
            if self.acquired:
                self.connection.execute(
                    text(
                        "SELECT "
                        "pg_advisory_unlock(:lock_key)"
                    ),
                    {
                        "lock_key": self.lock_key,
                    },
                )

                self.acquired = False

        finally:
            self.connection.close()
