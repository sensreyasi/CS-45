"""Authorized, bounded PostgreSQL reads of typed scientific results."""

from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.authorization_contract import Principal
from app.auth.resource_policy import DatabaseAuthorizationPolicy
from app.models.database_models import (
    IngestionJob,
    TargetProfileVersionModel,
    WesMaskRecord,
)
from app.services.dataset_permission_service import (
    SqlAlchemyDatasetScopeReader,
)
from app.services.scientific_target_repository import (
    LINEAGE_COLUMNS,
    TARGET_MODELS,
    ScientificTargetIntegrityError,
)


class ScientificResultReader:
    """Read one bounded page after job authorization.

    The caller must supply the verified request principal.
    Decimal values are represented as strings to preserve precision in JSON.
    """

    def __init__(self, session: Session) -> None:
        self.session = session
        self.policy = DatabaseAuthorizationPolicy(
            SqlAlchemyDatasetScopeReader(session)
        )

    def get_page(
        self,
        principal: Principal,
        job_id: UUID | str,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> dict:
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        if type(offset) is not int or offset < 0:
            raise ValueError("offset must be non-negative")
        if principal.role not in ("ADMIN", "VIEWER"):
            raise HTTPException(
                status_code=403,
                detail="Insufficient permissions",
            )

        job_key = str(UUID(str(job_id)))
        self.policy.require_job_read(principal, job_key)

        job = self.session.get(IngestionJob, job_key)
        if job is None:
            raise HTTPException(
                status_code=404,
                detail="Ingestion job not found",
            )

        if job.target_profile_version_id is None:
            raise ScientificTargetIntegrityError(
                "Job has no pinned target profile version"
            )

        version = self.session.get(
            TargetProfileVersionModel,
            job.target_profile_version_id,
        )
        model = (
            TARGET_MODELS.get(version.target_kind)
            if version is not None
            else None
        )
        if model is None:
            raise ScientificTargetIntegrityError(
                "Job target profile is unavailable or unsupported"
            )

        filters = (
            model.job_id == job_key,
            model.target_profile_version_id
            == job.target_profile_version_id,
            model.schema_configuration_version_id
            == job.schema_configuration_version_id,
        )

        total = self.session.scalar(
            select(func.count())
            .select_from(model)
            .where(*filters)
        )

        rows = self.session.scalars(
            select(model)
            .where(*filters)
            .order_by(model.source_record_number, model.id)
            .limit(limit)
            .offset(offset)
        ).all()

        masks_by_parent = {}
        if version.target_kind == "wes" and rows:
            masks = self.session.scalars(
                select(WesMaskRecord)
                .where(WesMaskRecord.parent_id.in_([row.id for row in rows]))
                .order_by(WesMaskRecord.parent_id, WesMaskRecord.mask_index)
            ).all()
            for mask in masks:
                mask_values = {}
                for column in WesMaskRecord.__table__.columns:
                    if column.name in {"id", "parent_id"}:
                        continue
                    value = getattr(mask, column.name)
                    mask_values[column.name] = (
                        str(value) if isinstance(value, Decimal) else value
                    )
                masks_by_parent.setdefault(mask.parent_id, []).append(
                    mask_values
                )

        records = []
        for row in rows:
            values = {}
            for column in model.__table__.columns:
                if column.name in LINEAGE_COLUMNS:
                    continue
                value = getattr(row, column.name)
                values[column.name] = (
                    str(value) if isinstance(value, Decimal) else value
                )

            if version.target_kind == "wes":
                values["masks"] = masks_by_parent.get(row.id, [])

            records.append({
                "job_id": row.job_id,
                "source_record_number": row.source_record_number,
                "source_line": row.source_line,
                "schema_configuration_version_id": (
                    row.schema_configuration_version_id
                ),
                "target_profile_version_id": (
                    row.target_profile_version_id
                ),
                "values": values,
                "created_at": row.created_at,
            })

        return {
            "job_id": job_key,
            "total": int(total or 0),
            "limit": limit,
            "offset": offset,
            "records": records,
        }
