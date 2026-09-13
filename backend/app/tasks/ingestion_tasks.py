from app.celery_app import celery_app
from app.database.connection import SessionLocal
from app.services.database_service import (
    fail_job,
    get_ingestion_job,
    start_job,
)


@celery_app.task(name="process_ingestion_job")
def process_ingestion_job(job_id: str):
    database_session = SessionLocal()
    job = None

    try:
        job = get_ingestion_job(
            database_session=database_session,
            job_id=job_id,
        )

        if job is None:
            return {
                "job_id": job_id,
                "status": "failed",
                "message": "Ingestion job not found",
            }

        if job.status in {"received", "failed"}:
            job = start_job(
                database_session=database_session,
                job_id=job_id,
            )

        filename = None

        if job.file_asset is not None:
            filename = job.file_asset.original_filename

        return {
            "job_id": str(job.job_id),
            "status": job.status,
            "filename": filename,
        }

    except ValueError:
        database_session.rollback()

        return {
            "job_id": job_id,
            "status": "failed",
            "message": "Invalid ingestion job",
        }

    except Exception:
        database_session.rollback()

        if job is not None:
            try:
                fail_job(
                    database_session=database_session,
                    job_id=job_id,
                    error_message="Worker processing failed",
                )
            except Exception:
                database_session.rollback()

        return {
            "job_id": job_id,
            "status": "failed",
            "message": "Worker processing failed",
        }

    finally:
        database_session.close()