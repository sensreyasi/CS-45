"""Database-backed, crash-released ownership for ingestion jobs.

A session-level PostgreSQL advisory lock is held on a separate connection for
the *whole* worker run. PostgreSQL releases it if the worker process/connection
terminates. Recovery may enqueue a stuck job only while it owns the same lock.
"""

from contextlib import contextmanager
from hashlib import sha256
from uuid import UUID

from sqlalchemy import text

from app.database.connection import engine


def _job_lock_key(job_id: str) -> int:
    """Stable signed 64-bit advisory-lock key in this application's namespace."""
    normalized_id = UUID(str(job_id))
    digest = sha256(b"cs45-ingestion-worker:" + normalized_id.bytes).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=True)


@contextmanager
def try_job_lock(job_id: str):
    """Yield whether this process exclusively owns the job until exit.

    Keep the connection checked out for the entire protected operation. Unlike
    a timeout-based lease, a live worker is never treated as stale merely
    because a long ingestion batch has not produced a heartbeat.
    """
    lock_key = _job_lock_key(job_id)

    with engine.connect() as connection:
        acquired = bool(
            connection.execute(
                text("SELECT pg_try_advisory_lock(:job_lock_key)"),
                {"job_lock_key": lock_key},
            ).scalar()
        )
        # Session-level locks survive transaction commits.
        connection.commit()
        if not acquired:
            yield False
            return

        try:
            yield True
        finally:
            # Explicitly unlock before returning the connection to the pool.
            try:
                connection.execute(
                    text("SELECT pg_advisory_unlock(:job_lock_key)"),
                    {"job_lock_key": lock_key},
                )
                connection.commit()
            except Exception:
                # A broken connection cannot be returned to the pool as an
                # apparently healthy owner of a session-level advisory lock.
                connection.invalidate()
                raise
