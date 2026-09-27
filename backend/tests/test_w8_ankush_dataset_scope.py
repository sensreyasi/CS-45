from hashlib import sha256
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import delete, select

from app.database.connection import SessionLocal
from app.models.database_models import (
    Dataset,
    FileAsset,
    IngestionJob,
)
from app.services.async_upload_service import (
    create_and_queue_ingestion,
)
from app.services.database_service import (
    complete_job,
    create_dataset,
    create_file_asset,
    create_ingestion_job,
)
from app.services.dataset_permission_service import (
    SqlAlchemyDatasetScopeReader,
)
from app.services.dataset_scoped_duplicate_service import (
    find_completed_duplicate_in_owner_scope,
)
from app.services.ingestion_service import (
    _find_dataset_version,
)


class FakeDatasetScopeReader:
    """
    Test double for Mayur's Week 8
    SqlAlchemyDatasetScopeReader.
    """

    def __init__(
        self,
        owner_by_dataset_id: dict[int, str],
    ):
        self.owner_by_dataset_id = (
            owner_by_dataset_id
        )

    def get_dataset_owner_sub(
        self,
        dataset_id: int,
    ) -> str | None:
        return self.owner_by_dataset_id.get(
            dataset_id
        )


def checksum(
    value: str,
) -> str:
    return sha256(
        value.encode("utf-8")
    ).hexdigest()


def remove_datasets(
    dataset_ids: list[int],
) -> None:
    with SessionLocal() as database_session:
        database_session.rollback()

        for dataset_id in dataset_ids:
            database_session.execute(
                delete(Dataset).where(
                    Dataset.id == dataset_id
                )
            )

        database_session.commit()


def create_completed_job(
    database_session,
    *,
    dataset_id: int,
    checksum_sha256: str,
    stored_filename: str,
) -> str:
    file_asset = create_file_asset(
        database_session=database_session,
        dataset_id=dataset_id,
        original_filename="scope-test.json",
        stored_filename=stored_filename,
        file_size=100,
        checksum_sha256=checksum_sha256,
    )

    job_id = str(uuid4())

    create_ingestion_job(
        database_session=database_session,
        job_id=job_id,
        file_id=file_asset.id,
        status="received",
    )

    complete_job(
        database_session=database_session,
        job_id=job_id,
        total_records=0,
        accepted_count=0,
        rejected_count=0,
    )

    return job_id


def test_same_name_and_checksum_reuse_only_owner_job():
    database_session = SessionLocal()
    dataset_ids = []

    try:
        logical_name = (
            f"w8-shared-name-{uuid4().hex}"
        )

        same_checksum = checksum(
            "identical-scientific-content"
        )

        dataset_a = create_dataset(
            database_session=database_session,
            name=logical_name,
        )

        dataset_b = create_dataset(
            database_session=database_session,
            name=logical_name,
        )

        dataset_ids.extend(
            [
                dataset_a.id,
                dataset_b.id,
            ]
        )

        job_a = create_completed_job(
            database_session,
            dataset_id=dataset_a.id,
            checksum_sha256=same_checksum,
            stored_filename=(
                "raw/viewer-a.json"
            ),
        )

        job_b = create_completed_job(
            database_session,
            dataset_id=dataset_b.id,
            checksum_sha256=same_checksum,
            stored_filename=(
                "raw/viewer-b.json"
            ),
        )

        scope_reader = FakeDatasetScopeReader(
            {
                dataset_a.id:
                    "viewer-a-sub",
                dataset_b.id:
                    "viewer-b-sub",
            }
        )

        result_a = (
            find_completed_duplicate_in_owner_scope(
                database_session=database_session,
                dataset_name=logical_name,
                checksum_sha256=same_checksum,
                subject="viewer-a-sub",
                scope_reader=scope_reader,
            )
        )

        result_b = (
            find_completed_duplicate_in_owner_scope(
                database_session=database_session,
                dataset_name=logical_name,
                checksum_sha256=same_checksum,
                subject="viewer-b-sub",
                scope_reader=scope_reader,
            )
        )

        assert result_a.dataset is not None
        assert (
            result_a.dataset.id
            == dataset_a.id
        )
        assert (
            str(result_a.completed_job.job_id)
            == job_a
        )

        assert result_b.dataset is not None
        assert (
            result_b.dataset.id
            == dataset_b.id
        )
        assert (
            str(result_b.completed_job.job_id)
            == job_b
        )

        assert job_a != job_b

    finally:
        database_session.close()
        remove_datasets(dataset_ids)


def test_cross_user_duplicate_is_not_disclosed():
    database_session = SessionLocal()
    dataset_ids = []

    try:
        logical_name = (
            f"w8-private-{uuid4().hex}"
        )

        same_checksum = checksum(
            "private-scientific-content"
        )

        dataset_a = create_dataset(
            database_session=database_session,
            name=logical_name,
        )

        dataset_ids.append(
            dataset_a.id
        )

        create_completed_job(
            database_session,
            dataset_id=dataset_a.id,
            checksum_sha256=same_checksum,
            stored_filename=(
                "raw/private-viewer-a.json"
            ),
        )

        scope_reader = FakeDatasetScopeReader(
            {
                dataset_a.id:
                    "viewer-a-sub",
            }
        )

        result = (
            find_completed_duplicate_in_owner_scope(
                database_session=database_session,
                dataset_name=logical_name,
                checksum_sha256=same_checksum,
                subject="viewer-b-sub",
                scope_reader=scope_reader,
            )
        )

        # Viewer B must not learn that Viewer A's
        # dataset or completed duplicate exists.
        assert result.dataset is None
        assert result.completed_job is None

    finally:
        database_session.close()
        remove_datasets(dataset_ids)


def test_changed_content_is_not_duplicate():
    database_session = SessionLocal()
    dataset_ids = []

    try:
        logical_name = (
            f"w8-version-{uuid4().hex}"
        )

        dataset = create_dataset(
            database_session=database_session,
            name=logical_name,
        )

        dataset_ids.append(dataset.id)

        create_completed_job(
            database_session,
            dataset_id=dataset.id,
            checksum_sha256=checksum(
                "version-one"
            ),
            stored_filename="raw/v1.json",
        )

        scope_reader = FakeDatasetScopeReader(
            {
                dataset.id:
                    "viewer-a-sub",
            }
        )

        result = (
            find_completed_duplicate_in_owner_scope(
                database_session=database_session,
                dataset_name=logical_name,
                checksum_sha256=checksum(
                    "version-two"
                ),
                subject="viewer-a-sub",
                scope_reader=scope_reader,
            )
        )

        # Same owned logical dataset is found,
        # but changed content is not a duplicate.
        assert result.dataset is not None
        assert result.dataset.id == dataset.id
        assert result.completed_job is None

    finally:
        database_session.close()
        remove_datasets(dataset_ids)


def test_same_scope_queued_job_is_reusable():
    from app.services.dataset_scoped_duplicate_service import (
        find_reusable_duplicate_in_owner_scope,
    )

    database_session = SessionLocal()
    dataset_ids = []

    try:
        logical_name = (
            f"w8-queued-{uuid4().hex}"
        )

        same_checksum = checksum(
            "queued-identical-content"
        )

        dataset = create_dataset(
            database_session=database_session,
            name=logical_name,
        )

        dataset_ids.append(dataset.id)

        file_asset = create_file_asset(
            database_session=database_session,
            dataset_id=dataset.id,
            original_filename="queued.json",
            stored_filename="raw/queued.json",
            file_size=100,
            checksum_sha256=same_checksum,
        )

        queued_job_id = str(uuid4())

        create_ingestion_job(
            database_session=database_session,
            job_id=queued_job_id,
            file_id=file_asset.id,
            status="queued",
        )

        scope_reader = FakeDatasetScopeReader(
            {
                dataset.id:
                    "viewer-a-sub",
            }
        )

        result = (
            find_reusable_duplicate_in_owner_scope(
                database_session=database_session,
                dataset_name=logical_name,
                checksum_sha256=same_checksum,
                subject="viewer-a-sub",
                scope_reader=scope_reader,
            )
        )

        assert result.dataset is not None
        assert result.dataset.id == dataset.id
        assert result.completed_job is not None

        assert (
            str(result.completed_job.job_id)
            == queued_job_id
        )

    finally:
        database_session.close()
        remove_datasets(dataset_ids)


def test_real_sqlalchemy_scope_reader_complete_upload_path():
    database_session = SessionLocal()
    dataset_ids = []

    logical_name = (
        f"w8-real-scope-{uuid4().hex}"
    )
    filename = f"{logical_name}.json"

    owner_a = "w8-real-owner-a"
    owner_b = "w8-real-owner-b"

    checksum_v1 = checksum(
        "real-reader-version-one"
    )
    checksum_v2 = checksum(
        "real-reader-version-two"
    )

    try:
        scope_reader = (
            SqlAlchemyDatasetScopeReader(
                database_session
            )
        )

        with patch(
            "app.services.async_upload_service."
            "process_ingestion_job.delay"
        ):
            first = create_and_queue_ingestion(
                database_session=database_session,
                original_filename=filename,
                stored_filename=(
                    "raw/real-reader-a-v1.json"
                ),
                file_size=123,
                checksum_sha256=checksum_v1,
                subject=owner_a,
                scope_reader=scope_reader,
            )

            dataset_a = database_session.scalar(
                select(Dataset).where(
                    Dataset.name == logical_name,
                    Dataset.owner == owner_a,
                )
            )

            assert dataset_a is not None
            dataset_ids.append(dataset_a.id)

            assert dataset_a.owner == owner_a
            assert (
                scope_reader.get_dataset_owner_sub(
                    dataset_a.id
                )
                == owner_a
            )

            # Same subject + same dataset + same
            # checksum must reuse the existing job.
            duplicate = create_and_queue_ingestion(
                database_session=database_session,
                original_filename=filename,
                stored_filename=(
                    "raw/real-reader-a-duplicate.json"
                ),
                file_size=123,
                checksum_sha256=checksum_v1,
                subject=owner_a,
                scope_reader=scope_reader,
            )

            assert duplicate.duplicate is True
            assert duplicate.job_id == first.job_id

            # Another authenticated subject must not
            # discover or reuse owner A's job.
            other_owner = create_and_queue_ingestion(
                database_session=database_session,
                original_filename=filename,
                stored_filename=(
                    "raw/real-reader-b-v1.json"
                ),
                file_size=123,
                checksum_sha256=checksum_v1,
                subject=owner_b,
                scope_reader=scope_reader,
            )

            assert other_owner.duplicate is False
            assert other_owner.job_id != first.job_id

            dataset_b = database_session.scalar(
                select(Dataset).where(
                    Dataset.name == logical_name,
                    Dataset.owner == owner_b,
                )
            )

            assert dataset_b is not None
            dataset_ids.append(dataset_b.id)
            assert dataset_b.id != dataset_a.id

            assert (
                scope_reader.get_dataset_owner_sub(
                    dataset_b.id
                )
                == owner_b
            )

            # Changed content from owner A must stay
            # inside A's logical dataset and create
            # another dataset version/job.
            changed = create_and_queue_ingestion(
                database_session=database_session,
                original_filename=filename,
                stored_filename=(
                    "raw/real-reader-a-v2.json"
                ),
                file_size=456,
                checksum_sha256=checksum_v2,
                subject=owner_a,
                scope_reader=scope_reader,
            )

            assert changed.duplicate is False
            assert changed.job_id != first.job_id

        version_one = _find_dataset_version(
            database_session=database_session,
            dataset_id=dataset_a.id,
            checksum_sha256=checksum_v1,
        )
        version_two = _find_dataset_version(
            database_session=database_session,
            dataset_id=dataset_a.id,
            checksum_sha256=checksum_v2,
        )

        assert version_one is not None
        assert version_two is not None
        assert version_one.id != version_two.id

        # First upload + changed-content upload.
        # The duplicate request must not create a
        # third database ingestion job.
        owner_a_jobs = database_session.scalars(
            select(IngestionJob)
            .join(
                FileAsset,
                IngestionJob.file_id
                == FileAsset.id,
            )
            .where(
                FileAsset.dataset_id
                == dataset_a.id
            )
        ).all()

        assert len(owner_a_jobs) == 2

    finally:
        database_session.close()
        remove_datasets(dataset_ids)
