"""Database-backed Week 8 dataset and job authorization policy."""
# ruff: noqa: I001

from fastapi import HTTPException

from app.auth.authorization_contract import DatasetScopeReader, Principal


_NOT_FOUND_DETAIL = "Ingestion job not found"
_DATASET_NOT_FOUND_DETAIL = "Dataset not found"


def _not_found(detail: str) -> HTTPException:
    return HTTPException(
        status_code=404,
        detail=detail,
    )


class DatabaseAuthorizationPolicy:
    """
    Enforce the Week 8 role ceiling plus dataset resource scope.

    ADMIN keeps global resource access. VIEWER access requires dataset
    ownership or an explicit READ grant. Missing and inaccessible resources
    use the same 404 response to avoid identifier enumeration.
    """

    def __init__(
        self,
        scope_reader: DatasetScopeReader,
    ) -> None:
        self.scope_reader = scope_reader

    def require_dataset_read(
        self,
        principal: Principal,
        dataset_id: int,
    ) -> None:
        owner_sub = (
            self.scope_reader
            .get_dataset_owner_sub(dataset_id)
        )

        if owner_sub is None:
            raise _not_found(
                _DATASET_NOT_FOUND_DETAIL
            )

        if principal.role == "ADMIN":
            return

        if owner_sub == principal.sub:
            return

        if (
            self.scope_reader
            .has_dataset_read_grant(
                dataset_id,
                principal.sub,
            )
        ):
            return

        raise _not_found(
            _DATASET_NOT_FOUND_DETAIL
        )

    def require_job_read(
        self,
        principal: Principal,
        job_id: str,
    ) -> int:
        try:
            dataset_id = (
                self.scope_reader
                .get_job_dataset_id(job_id)
            )
        except ValueError:
            dataset_id = None

        if dataset_id is None:
            raise _not_found(
                _NOT_FOUND_DETAIL
            )

        try:
            self.require_dataset_read(
                principal,
                dataset_id,
            )
        except HTTPException as error:
            if error.status_code == 404:
                raise _not_found(
                    _NOT_FOUND_DETAIL
                ) from error
            raise

        return dataset_id
