"""Real PostgreSQL regression for exclusive, crash-released ingestion ownership.

Unlike unit tests, this verifies that *separate database connections*
actually contend for the same PostgreSQL session advisory lock.
"""

from app.services.job_recovery_lock import try_job_lock


FIRST_JOB = "11111111-1111-1111-1111-111111111111"
SECOND_JOB = "22222222-2222-2222-2222-222222222222"


def test_real_postgres_lock_blocks_second_worker_until_release():
    with try_job_lock(FIRST_JOB) as first_worker:
        assert first_worker is True

        # A second DB session must not acquire the active worker's lock.
        with try_job_lock(FIRST_JOB) as second_worker:
            assert second_worker is False

        # Independent jobs can run concurrently.
        with try_job_lock(SECOND_JOB) as other_job:
            assert other_job is True

        # A rejected attempt must never release the current worker's lock.
        with try_job_lock(FIRST_JOB) as still_owned:
            assert still_owned is False

    # The same job is immediately recoverable after its owner releases it.
    with try_job_lock(FIRST_JOB) as recovered_worker:
        assert recovered_worker is True
