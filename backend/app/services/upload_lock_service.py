import asyncio
from hashlib import sha256

from sqlalchemy import text
from sqlalchemy.orm import Session


LOCK_POLL_INTERVAL_SECONDS = 0.05


def build_identical_upload_lock_key(
    subject: str,
    dataset_name: str,
    checksum_sha256: str,
) -> int:
    """
    Build a deterministic signed 64-bit PostgreSQL
    advisory-lock key for one authorised upload scope.

    Scope consists of:
    authenticated subject + logical dataset + checksum.
    """

    cleaned_subject = str(subject).strip()

    normalised_dataset = " ".join(
        dataset_name.strip().lower().split()
    )

    normalised_checksum = (
        checksum_sha256.strip().lower()
    )

    if not cleaned_subject:
        raise ValueError(
            "Subject cannot be empty."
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
        "cs45-identical-upload:v2\0"
        f"{cleaned_subject}\0"
        f"{normalised_dataset}\0"
        f"{normalised_checksum}"
    ).encode("utf-8")

    digest = sha256(material).digest()

    return int.from_bytes(
        digest[:8],
        byteorder="big",
        signed=True,
    )


class PostgresScopedUploadLock:
    """
    Session-level PostgreSQL advisory lock for
    simultaneous identical uploads in one
    authorised dataset scope.

    A dedicated connection remains open for the
    complete lock lifetime.
    """

    def __init__(
        self,
        database_session: Session,
        subject: str,
        dataset_name: str,
        checksum_sha256: str,
    ) -> None:
        self.lock_key = (
            build_identical_upload_lock_key(
                subject,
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

            # The advisory lock is session-level, so
            # it survives this transaction commit.
            self.connection.commit()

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

                self.connection.commit()
                self.acquired = False

        finally:
            self.connection.close()

    async def __aenter__(self):
        await self.acquire()
        return self

    async def __aexit__(
        self,
        exc_type,
        exc_value,
        traceback,
    ):
        self.release()
