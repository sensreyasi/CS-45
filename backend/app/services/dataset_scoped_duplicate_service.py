from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.authorization_contract import DatasetScopeReader
from app.models.database_models import (
    Dataset,
    FileAsset,
    IngestionJob,
    SchemaConfigurationVersion,
)

COMPLETED_JOB_STATUSES = (
    "completed",
    "completed_with_errors",
)

REUSABLE_JOB_STATUSES = (
    "queued",
    "running",
    "processing",
    *COMPLETED_JOB_STATUSES,
)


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


def target_profile_versions_are_compatible(
    *,
    selected_version_id: UUID | str | None,
    existing_version_id: UUID | str | None,
) -> bool:
    """Require exact immutable target-profile-version compatibility."""

    selected = (
        str(selected_version_id)
        if selected_version_id is not None
        else None
    )
    existing = (
        str(existing_version_id)
        if existing_version_id is not None
        else None
    )
    return selected == existing


def configuration_versions_are_compatible(
    *,
    selected_version_id: UUID | str | None,
    existing_version_id: UUID | str | None,
) -> bool:
    """Return whether two schema configuration versions can reuse results.

    Legacy uploads without a selected configuration version are compatible
    only with other legacy uploads. Configured uploads must use the exact
    same immutable configuration version.
    """

    selected = (
        str(selected_version_id)
        if selected_version_id is not None
        else None
    )
    existing = (
        str(existing_version_id)
        if existing_version_id is not None
        else None
    )

    return selected == existing


def find_dataset_in_owner_scope(
    *,
    database_session: Session,
    dataset_name: str,
    subject: str,
    scope_reader: DatasetScopeReader,
) -> Dataset | None:
    """
    Find a logical dataset only inside one owner's
    identity scope.

    A matching dataset owned by another subject is
    deliberately treated as invisible.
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


def _selected_configuration_is_active(
    *,
    database_session: Session,
    schema_configuration_version_id: UUID | str | None,
) -> bool:
    if schema_configuration_version_id is None:
        return True

    try:
        normalised_id = str(
            UUID(str(schema_configuration_version_id))
        )
    except (TypeError, ValueError, AttributeError):
        return False

    version = database_session.get(
        SchemaConfigurationVersion,
        normalised_id,
    )

    if version is None:
        return False

    return bool(
        version.is_active
        and version.configuration.is_active
    )


def _find_duplicate_job(
    *,
    database_session: Session,
    dataset: Dataset,
    checksum_sha256: str,
    statuses: tuple[str, ...],
    schema_configuration_version_id: UUID | str | None = None,
    target_profile_version_id: UUID | str | None = None,
) -> IngestionJob | None:
    if not _selected_configuration_is_active(
        database_session=database_session,
        schema_configuration_version_id=(
            schema_configuration_version_id
        ),
    ):
        return None

    candidate_jobs = database_session.scalars(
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
            IngestionJob.status.in_(statuses),
        )
        .order_by(
            FileAsset.uploaded_at.asc(),
            FileAsset.id.asc(),
        )
    ).all()

    for job in candidate_jobs:
        existing_version_id = getattr(
            job,
            "schema_configuration_version_id",
            None,
        )

        existing_target_profile_version_id = getattr(
            job,
            "target_profile_version_id",
            None,
        )

        if (
            configuration_versions_are_compatible(
                selected_version_id=(
                    schema_configuration_version_id
                ),
                existing_version_id=existing_version_id,
            )
            and target_profile_versions_are_compatible(
                selected_version_id=(
                    target_profile_version_id
                ),
                existing_version_id=(
                    existing_target_profile_version_id
                ),
            )
        ):
            return job

    return None


def find_completed_duplicate_in_owner_scope(
    *,
    database_session: Session,
    dataset_name: str,
    checksum_sha256: str,
    subject: str,
    scope_reader: DatasetScopeReader,
    schema_configuration_version_id: (
        UUID | str | None
    ) = None,
    target_profile_version_id: (
        UUID | str | None
    ) = None,
) -> ScopedDuplicateResult:
    """
    Find a completed duplicate only inside the
    authorised owner scope.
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

    job = _find_duplicate_job(
        database_session=database_session,
        dataset=dataset,
        checksum_sha256=checksum_sha256,
        statuses=COMPLETED_JOB_STATUSES,
        schema_configuration_version_id=(
            schema_configuration_version_id
        ),
        target_profile_version_id=(
            target_profile_version_id
        ),
    )

    return ScopedDuplicateResult(
        dataset=dataset,
        completed_job=job,
    )


def find_reusable_duplicate_in_owner_scope(
    *,
    database_session: Session,
    dataset_name: str,
    checksum_sha256: str,
    subject: str,
    scope_reader: DatasetScopeReader,
    schema_configuration_version_id: (
        UUID | str | None
    ) = None,
    target_profile_version_id: (
        UUID | str | None
    ) = None,
) -> ScopedDuplicateResult:
    """
    Find a reusable in-flight or completed job only
    inside the authorised owner scope.

    Failed jobs are deliberately excluded so a failed
    ingestion remains retryable.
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

    job = _find_duplicate_job(
        database_session=database_session,
        dataset=dataset,
        checksum_sha256=checksum_sha256,
        statuses=REUSABLE_JOB_STATUSES,
        schema_configuration_version_id=(
            schema_configuration_version_id
        ),
        target_profile_version_id=(
            target_profile_version_id
        ),
    )

    return ScopedDuplicateResult(
        dataset=dataset,
        completed_job=job,
    )
