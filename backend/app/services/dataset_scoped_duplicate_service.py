from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.database_models import (
    Dataset,
    FileAsset,
    IngestionJob,
)


class DatasetOwnerScopeReader(Protocol):
    """
    Minimal subset of the Week 8 DatasetScopeReader
    contract required by duplicate detection.

    Mayur's SqlAlchemyDatasetScopeReader satisfies
    this interface once W8-02 is integrated.
    """

    def get_dataset_owner_sub(
        self,
        dataset_id: int,
    ) -> str | None:
        ...


@dataclass(frozen=True)
class ScopedDuplicateResult:
    dataset: Dataset | None
    completed_job: IngestionJob | None


def _normalise_dataset_name(
    dataset_name: str,
) -> str:
    return " ".join(
        dataset_name.strip().lower().split()
    )


def _validate_subject(
    subject: str,
) -> str:
    if (
        not isinstance(subject, str)
        or not subject
        or subject != subject.strip()
    ):
        raise ValueError(
            "subject must be a non-empty "
            "verified identity"
        )

    return subject


def find_dataset_in_owner_scope(
    *,
    database_session: Session,
    dataset_name: str,
    subject: str,
    scope_reader: DatasetOwnerScopeReader,
) -> Dataset | None:
    """
    Find a logical dataset only inside one owner's
    identity scope.

    Datasets with the same name belonging to another
    subject are deliberately treated as invisible.
    """

    verified_subject = _validate_subject(
        subject
    )

    normalised_name = _normalise_dataset_name(
        dataset_name
    )

    if not normalised_name:
        raise ValueError(
            "dataset_name cannot be empty"
        )

    datasets = database_session.scalars(
        select(Dataset).order_by(
            Dataset.id.asc()
        )
    ).all()

    for dataset in datasets:
        if (
            _normalise_dataset_name(
                dataset.name
            )
            != normalised_name
        ):
            continue

        owner_sub = (
            scope_reader.get_dataset_owner_sub(
                dataset.id
            )
        )

        if owner_sub == verified_subject:
            return dataset

    return None


def find_completed_duplicate_in_owner_scope(
    *,
    database_session: Session,
    dataset_name: str,
    checksum_sha256: str,
    subject: str,
    scope_reader: DatasetOwnerScopeReader,
) -> ScopedDuplicateResult:
    """
    Resolve duplicate reuse only inside the owner's
    logical dataset scope.

    An identical checksum in another subject's dataset
    is not returned or disclosed.
    """

    dataset = find_dataset_in_owner_scope(
        database_session=database_session,
        dataset_name=dataset_name,
        subject=subject,
        scope_reader=scope_reader,
    )

    if dataset is None:
        return ScopedDuplicateResult(
            dataset=None,
            completed_job=None,
        )

    completed_job = database_session.scalars(
        select(IngestionJob)
        .join(
            FileAsset,
            IngestionJob.file_id
            == FileAsset.id,
        )
        .where(
            FileAsset.dataset_id
            == dataset.id,
            FileAsset.checksum_sha256
            == checksum_sha256,
            IngestionJob.status.in_(
                (
                    "completed",
                    "completed_with_errors",
                )
            ),
        )
        .order_by(
            FileAsset.uploaded_at.asc(),
            FileAsset.id.asc(),
        )
    ).first()

    return ScopedDuplicateResult(
        dataset=dataset,
        completed_job=completed_job,
    )
