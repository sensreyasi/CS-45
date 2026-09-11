from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.database_models import (
    Dataset,
    FileAsset,
)
from app.services.dataset_version_service import (
    StoredDatasetVersion,
    normalise_dataset_key,
)


class PostgresDatasetVersionRepository:
    """
    PostgreSQL implementation of the dataset
    version repository.

    Existing FileAsset records are ordered and
    interpreted as versions of the logical dataset.
    """

    def __init__(
        self,
        database_session: Session,
    ):
        self.database_session = database_session

    def get_versions(
        self,
        dataset_key: str,
    ) -> list[StoredDatasetVersion]:
        normalised_key = normalise_dataset_key(
            dataset_key
        )

        dataset_rows = self.database_session.execute(
            select(
                Dataset.id,
                Dataset.name,
            )
        ).all()

        matching_dataset_ids = [
            dataset_id
            for dataset_id, dataset_name
            in dataset_rows
            if normalise_dataset_key(
                dataset_name
            ) == normalised_key
        ]

        if not matching_dataset_ids:
            return []

        file_assets = (
            self.database_session
            .scalars(
                select(FileAsset)
                .where(
                    FileAsset.dataset_id.in_(
                        matching_dataset_ids
                    )
                )
                .order_by(
                    FileAsset.uploaded_at.asc(),
                    FileAsset.id.asc(),
                )
            )
            .all()
        )

        return [
            StoredDatasetVersion(
                version=index,
                checksum_sha256=(
                    file_asset.checksum_sha256
                ),
            )
            for index, file_asset
            in enumerate(
                file_assets,
                start=1,
            )
        ]
