"""Sreya/Mayur integration coverage for immutable target-profile persistence.

This module is skipped on the standalone Sreya branch and becomes active as
soon as Mayur's concrete repository is present in the combined branch.
"""

from unittest.mock import patch
from uuid import uuid4

import pytest

pytest.importorskip("app.services.target_profile_repository")

from app.database.connection import SessionLocal
from app.models.database_models import (
    IngestionJob,
    TargetProfileModel,
    TargetProfileVersionModel,
)
from app.services.async_upload_service import (
    create_and_queue_ingestion,
)
from app.services.checkpoint_service import prepare_job_retry
from app.services.target_profile_repository import (
    TargetProfileRepository,
)


def test_upload_pins_profile_before_queue_and_retry_preserves_it():
    session = SessionLocal()
    actor = f"sreya-w11-{uuid4()}"
    profile_id = str(uuid4())
    version_id = str(uuid4())

    try:
        profile = TargetProfileModel(
            id=profile_id,
            name=f"Sreya integration {uuid4()}",
            created_by=actor,
            is_active=True,
        )
        session.add(profile)
        session.flush()

        version = TargetProfileVersionModel(
            id=version_id,
            profile_id=profile_id,
            version=1,
            target_kind="gene_identifier_mapping",
            source_format="CSV",
            extraction_config={},
            fields=[
                {
                    "name": "gene_symbol",
                    "data_type": "string",
                    "required": True,
                    "nullable": False,
                }
            ],
            mappings=[
                {
                    "source_field": "symbol",
                    "target_field": "gene_symbol",
                }
            ],
            validation_rules=[],
            is_active=True,
            created_by=actor,
        )
        session.add(version)
        session.flush()
        profile.active_version_id = version_id
        session.commit()

        repository = TargetProfileRepository(session)

        filename = f"sreya-{uuid4()}.csv"

        with patch(
            "app.services.async_upload_service."
            "process_ingestion_job.delay"
        ) as queue_task:
            result = create_and_queue_ingestion(
                database_session=session,
                original_filename=filename,
                stored_filename=f"raw/{filename}",
                file_size=12,
                checksum_sha256=uuid4().hex + uuid4().hex,
                target_profile_version_id=version_id,
                target_profile_binder=repository,
            )

        job = session.get(IngestionJob, result.job_id)

        assert job is not None
        assert job.status == "queued"
        assert job.target_profile_version_id == version_id
        queue_task.assert_called_once_with(result.job_id)

        job.status = "failed"
        version.is_active = False
        profile.is_active = False
        session.commit()

        retried = prepare_job_retry(
            database_session=session,
            job_id=result.job_id,
        )

        assert retried.status == "queued"
        assert retried.target_profile_version_id == version_id
        assert repository.get_job_version(result.job_id).id == version_id

    finally:
        session.close()
