"""PostgreSQL repository for reusable schema configurations."""

from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.database_models import (
    SchemaConfiguration as SchemaConfigurationRecord,
)
from app.models.database_models import (
    SchemaConfigurationVersion as SchemaConfigurationVersionRecord,
)
from app.models.database_models import SchemaField
from app.schemas.schema_configuration import (
    CreateSchemaConfigurationRequest,
    CreateSchemaConfigurationVersionRequest,
)
from app.schemas.schema_configuration import (
    SchemaConfiguration as SchemaConfigurationResponse,
)
from app.schemas.schema_configuration import (
    SchemaConfigurationVersion as SchemaConfigurationVersionResponse,
)
from app.services.schema_configuration_contract import (
    SchemaConfigurationConflictError,
    SchemaConfigurationInactiveError,
    SchemaConfigurationNotFoundError,
)


def _clean_principal(principal_sub: str) -> str:
    if not isinstance(principal_sub, str):
        raise TypeError("principal_sub must be a string")

    cleaned = principal_sub.strip()

    if not cleaned:
        raise ValueError("principal_sub cannot be empty")

    if len(cleaned) > 255:
        raise ValueError("principal_sub cannot exceed 255 characters")

    return cleaned


def _normalise_uuid(value: UUID | str) -> str:
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError("identifier must be a valid UUID") from exc


def _to_configuration_response(
    record: SchemaConfigurationRecord,
) -> SchemaConfigurationResponse:
    return SchemaConfigurationResponse(
        id=record.id,
        name=record.name,
        description=record.description,
        active_version_id=record.active_version_id,
        is_active=record.is_active,
        created_by=record.created_by,
        created_at=record.created_at,
    )


def _to_version_response(
    record: SchemaConfigurationVersionRecord,
) -> SchemaConfigurationVersionResponse:
    return SchemaConfigurationVersionResponse(
        id=record.id,
        configuration_id=record.configuration_id,
        version=record.version_number,
        description=record.description,
        format=record.format,
        delimiter=record.delimiter,
        has_header=record.has_header,
        encoding=record.encoding,
        fields=[
            {
                "source_name": field.source_name,
                "target_name": field.target_name,
                "data_type": field.data_type,
                "required": field.required,
                "nullable": field.nullable,
            }
            for field in record.fields
        ],
        validation_rules=list(record.validation_rules or []),
        transformations=list(record.transformations or []),
        is_active=record.is_active,
        created_by=record.created_by,
        created_at=record.created_at,
    )


class SqlAlchemySchemaConfigurationRepository:
    """Implement Sreya's reader and writer persistence contracts."""

    def __init__(self, database_session: Session):
        self.database_session = database_session

    def list_accessible_configurations(
        self,
        principal_sub: str,
    ) -> list[SchemaConfigurationResponse]:
        """Return the shared catalogue of active configurations."""

        _clean_principal(principal_sub)

        records = self.database_session.scalars(
            select(SchemaConfigurationRecord)
            .where(SchemaConfigurationRecord.is_active.is_(True))
            .order_by(
                SchemaConfigurationRecord.name,
                SchemaConfigurationRecord.id,
            )
        ).all()

        return [_to_configuration_response(record) for record in records]

    def get_configuration(
        self,
        principal_sub: str,
        configuration_id: UUID,
    ) -> SchemaConfigurationResponse | None:
        """Return one active shared-catalogue configuration."""

        _clean_principal(principal_sub)
        normalised_id = _normalise_uuid(configuration_id)

        record = self.database_session.scalar(
            select(SchemaConfigurationRecord).where(
                SchemaConfigurationRecord.id == normalised_id,
                SchemaConfigurationRecord.is_active.is_(True),
            )
        )

        if record is None:
            return None

        return _to_configuration_response(record)

    def get_configuration_version(
        self,
        configuration_version_id: UUID,
    ) -> SchemaConfigurationVersionResponse | None:
        """Resolve the exact version selected by an ingestion job."""

        normalised_id = _normalise_uuid(configuration_version_id)

        record = self.database_session.scalar(
            select(SchemaConfigurationVersionRecord)
            .options(
                selectinload(
                    SchemaConfigurationVersionRecord.fields
                ),
                selectinload(
                    SchemaConfigurationVersionRecord.configuration
                ),
            )
            .where(SchemaConfigurationVersionRecord.id == normalised_id)
        )

        if record is None:
            return None

        if (
            not record.is_active
            or not record.configuration.is_active
        ):
            raise SchemaConfigurationInactiveError(
                "Schema configuration version is inactive"
            )

        return _to_version_response(record)

    def get_configuration_version_for_job(
        self,
        configuration_version_id: UUID,
    ) -> SchemaConfigurationVersionResponse | None:
        """
        Resolve an immutable version already attached to a job.

        Previously selected versions remain readable for retry and
        provenance even when inactive for new uploads.
        """

        normalised_id = _normalise_uuid(
            configuration_version_id
        )

        record = self.database_session.scalar(
            select(
                SchemaConfigurationVersionRecord
            )
            .options(
                selectinload(
                    SchemaConfigurationVersionRecord.fields
                )
            )
            .where(
                SchemaConfigurationVersionRecord.id
                == normalised_id
            )
        )

        if record is None:
            return None

        return _to_version_response(record)

    def create_configuration(
        self,
        principal_sub: str,
        request: CreateSchemaConfigurationRequest,
    ) -> SchemaConfigurationResponse:
        """Create a configuration and immutable version one atomically."""

        created_by = _clean_principal(principal_sub)

        duplicate = self.database_session.scalar(
            select(SchemaConfigurationRecord.id).where(
                SchemaConfigurationRecord.created_by == created_by,
                SchemaConfigurationRecord.name == request.name,
            )
        )

        if duplicate is not None:
            raise SchemaConfigurationConflictError(
                "Schema configuration already exists"
            )

        configuration = SchemaConfigurationRecord(
            id=str(uuid4()),
            name=request.name,
            description=request.description,
            created_by=created_by,
            is_active=True,
        )

        version = self._build_version(
            configuration_id=configuration.id,
            version_number=1,
            created_by=created_by,
            request=request,
        )

        try:
            self.database_session.add(configuration)
            self.database_session.flush()

            self.database_session.add(version)
            self.database_session.flush()

            configuration.active_version_id = version.id

            self.database_session.commit()
            self.database_session.refresh(configuration)

            return _to_configuration_response(configuration)

        except IntegrityError as exc:
            self.database_session.rollback()

            raise SchemaConfigurationConflictError(
                "Schema configuration already exists"
            ) from exc

        except Exception:
            self.database_session.rollback()
            raise

    def create_version(
        self,
        principal_sub: str,
        configuration_id: UUID,
        request: CreateSchemaConfigurationVersionRequest,
    ) -> SchemaConfigurationVersionResponse:
        """Append a new immutable version and make it active."""

        created_by = _clean_principal(principal_sub)
        normalised_id = _normalise_uuid(configuration_id)

        try:
            configuration = self.database_session.scalar(
                select(SchemaConfigurationRecord)
                .where(
                    SchemaConfigurationRecord.id == normalised_id,
                    SchemaConfigurationRecord.is_active.is_(True),
                )
                .with_for_update()
            )

            if configuration is None:
                raise SchemaConfigurationNotFoundError("Schema configuration not found")

            latest_version = self.database_session.scalar(
                select(func.max(SchemaConfigurationVersionRecord.version_number)).where(
                    SchemaConfigurationVersionRecord.configuration_id == normalised_id
                )
            )

            version = self._build_version(
                configuration_id=normalised_id,
                version_number=(latest_version or 0) + 1,
                created_by=created_by,
                request=request,
            )

            self.database_session.add(version)
            self.database_session.flush()

            configuration.active_version_id = version.id

            self.database_session.commit()
            self.database_session.refresh(version)

            return _to_version_response(version)

        except SchemaConfigurationNotFoundError:
            self.database_session.rollback()
            raise

        except IntegrityError as exc:
            self.database_session.rollback()

            raise SchemaConfigurationConflictError(
                "Schema configuration version conflict"
            ) from exc

        except Exception:
            self.database_session.rollback()
            raise

    def set_configuration_active(
        self,
        principal_sub: str,
        configuration_id: UUID,
        *,
        is_active: bool,
    ) -> SchemaConfigurationResponse:
        """Activate or deactivate a reusable configuration."""

        _clean_principal(principal_sub)
        normalised_id = _normalise_uuid(
            configuration_id
        )

        try:
            configuration = self.database_session.scalar(
                select(
                    SchemaConfigurationRecord
                )
                .where(
                    SchemaConfigurationRecord.id
                    == normalised_id
                )
                .with_for_update()
            )

            if configuration is None:
                raise SchemaConfigurationNotFoundError(
                    "Schema configuration not found"
                )

            configuration.is_active = is_active

            self.database_session.commit()
            self.database_session.refresh(
                configuration
            )

            return _to_configuration_response(
                configuration
            )

        except SchemaConfigurationNotFoundError:
            self.database_session.rollback()
            raise

        except Exception:
            self.database_session.rollback()
            raise

    @staticmethod
    def _build_version(
        configuration_id: str,
        version_number: int,
        created_by: str,
        request: (
            CreateSchemaConfigurationRequest | CreateSchemaConfigurationVersionRequest
        ),
    ) -> SchemaConfigurationVersionRecord:
        return SchemaConfigurationVersionRecord(
            id=str(uuid4()),
            configuration_id=configuration_id,
            version_number=version_number,
            description=request.description,
            format=request.format,
            delimiter=request.delimiter,
            has_header=request.has_header,
            encoding=request.encoding,
            validation_rules=[
                rule.model_dump(mode="json") for rule in request.validation_rules
            ],
            transformations=[
                transformation.model_dump(mode="json")
                for transformation in request.transformations
            ],
            is_active=True,
            created_by=created_by,
            fields=[
                SchemaField(
                    position=position,
                    source_name=field.source_name,
                    target_name=field.target_name,
                    data_type=field.data_type,
                    required=field.required,
                    nullable=field.nullable,
                )
                for position, field in enumerate(
                    request.fields,
                    start=1,
                )
            ],
        )
