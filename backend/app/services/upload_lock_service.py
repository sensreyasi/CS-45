import asyncio
from hashlib import sha256

from sqlalchemy import text
from sqlalchemy.orm import Session

LOCK_POLL_INTERVAL_SECONDS = 0.05
DEFAULT_LOCK_TIMEOUT_SECONDS = 5.0


def build_dataset_scope_lock_key(
    subject: str,
    dataset_name: str,
) -> int:
    """
    Build one deterministic PostgreSQL advisory-lock
    key for an authorised logical dataset.

    The checksum is deliberately NOT part of the key.
    Different content for the same owner + dataset must
    serialize so it becomes another dataset version
    rather than racing to create another logical dataset.
    """

    if not isinstance(subject, str):
        raise TypeError("subject must be a string")

    cleaned_subject = subject.strip()

    normalised_dataset = " ".join(
        dataset_name.strip().lower().split()
    )

    if not cleaned_subject:
        raise ValueError(
            "Subject cannot be empty."
        )

    if not normalised_dataset:
        raise ValueError(
            "Dataset name cannot be empty."
        )

    material = (
        "cs45-dataset-scope:v3\0"
        f"{cleaned_subject}\0"
        f"{normalised_dataset}"
    ).encode()

    digest = sha256(material).digest()

    return int.from_bytes(
        digest[:8],
        byteorder="big",
        signed=True,
    )


class PostgresScopedUploadLock:
    """
    Session-level PostgreSQL advisory lock protecting
    one authorised logical dataset.

    The dedicated connection is always closed if lock
    acquisition fails, times out, or is cancelled.
    """

    def __init__(
        self,
        database_session: Session,
        subject: str,
        dataset_name: str,
        timeout_seconds: float = (
            DEFAULT_LOCK_TIMEOUT_SECONDS
        ),
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError(
                "timeout_seconds must be positive"
            )

        self.lock_key = (
            build_dataset_scope_lock_key(
                subject,
                dataset_name,
            )
        )

        self.timeout_seconds = timeout_seconds

        bind = database_session.get_bind()

        engine = getattr(
            bind,
            "engine",
            bind,
        )

        self.connection = engine.connect()
        self.acquired = False

    async def acquire(self) -> None:
        if self.connection.closed:
            raise RuntimeError(
                "Upload lock connection is closed"
            )

        try:
            async with asyncio.timeout(
                self.timeout_seconds
            ):
                while True:
                    acquired = (
                        self.connection.execute(
                            text(
                                "SELECT "
                                "pg_try_advisory_lock"
                                "(:lock_key)"
                            ),
                            {
                                "lock_key":
                                    self.lock_key,
                            },
                        ).scalar_one()
                    )

                    # Session-level advisory locks
                    # survive transaction commits.
                    self.connection.commit()

                    if bool(acquired):
                        self.acquired = True
                        return

                    await asyncio.sleep(
                        LOCK_POLL_INTERVAL_SECONDS
                    )

        except BaseException:
            # Closing the dedicated PostgreSQL
            # connection releases any session-level
            # advisory lock it may own.
            self.acquired = False

            if not self.connection.closed:
                self.connection.close()

            raise

    def release(self) -> None:
        if self.connection.closed:
            self.acquired = False
            return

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

        finally:
            self.acquired = False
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
