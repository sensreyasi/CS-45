from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import relationship

from app.database.connection import Base


class Dataset(Base):
    __tablename__ = "datasets"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    owner = Column(
        String(255),
        nullable=False,
        index=True,
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    versions = relationship(
        "DatasetVersion",
        back_populates="dataset",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    files = relationship(
        "FileAsset",
        back_populates="dataset",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    permissions = relationship(
        "DatasetPermission",
        back_populates="dataset",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class DatasetPermission(Base):
    """Explicit identity permission for one dataset."""

    __tablename__ = "dataset_permissions"

    id = Column(Integer, primary_key=True)

    dataset_id = Column(
        Integer,
        ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    subject = Column(
        String(255),
        nullable=False,
        index=True,
    )

    permission = Column(
        String(16),
        nullable=False,
        server_default="READ",
    )

    granted_by = Column(
        String(255),
        nullable=False,
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "dataset_id",
            "subject",
            "permission",
            name="uq_dataset_permissions_dataset_subject_permission",
        ),
        CheckConstraint(
            "permission IN ('READ')",
            name="ck_dataset_permissions_permission",
        ),
    )

    dataset = relationship(
        "Dataset",
        back_populates="permissions",
    )


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"

    id = Column(Integer, primary_key=True)
    dataset_id = Column(
        Integer,
        ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version_number = Column(Integer, nullable=False)
    checksum_sha256 = Column(
        String(64),
        nullable=False,
        index=True,
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "dataset_id",
            "version_number",
            name="uq_dataset_versions_dataset_version",
        ),
        CheckConstraint(
            "version_number >= 1",
            name="ck_dataset_versions_version_positive",
        ),
    )

    dataset = relationship(
        "Dataset",
        back_populates="versions",
    )

    files = relationship(
        "FileAsset",
        back_populates="dataset_version",
    )


class FileAsset(Base):
    """
    Existing Week 5 source-file table.

    The table name remains file_assets for backward compatibility
    with the existing upload and storage implementations.
    """

    __tablename__ = "file_assets"

    id = Column(Integer, primary_key=True)
    dataset_id = Column(
        Integer,
        ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    dataset_version_id = Column(
        Integer,
        ForeignKey(
            "dataset_versions.id",
            name=("fk_file_assets_dataset_version_id_dataset_versions"),
            ondelete="SET NULL",
        ),
        nullable=True,
        index=True,
    )
    original_filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), nullable=False)
    file_size = Column(BigInteger, nullable=False)
    checksum_sha256 = Column(
        String(64),
        nullable=False,
        index=True,
    )
    source_format = Column(
        String(16),
        nullable=False,
        server_default="csv",
    )
    parser_version = Column(
        String(50),
        nullable=False,
        server_default="csv-v1",
    )
    uploaded_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    dataset = relationship(
        "Dataset",
        back_populates="files",
    )

    dataset_version = relationship(
        "DatasetVersion",
        back_populates="files",
    )

    jobs = relationship(
        "IngestionJob",
        back_populates="file_asset",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class SchemaConfiguration(Base):
    """Named reusable schema configuration."""

    __tablename__ = "schema_configurations"

    id = Column(
        UUID(as_uuid=False),
        primary_key=True,
    )
    name = Column(
        String(255),
        nullable=False,
    )
    description = Column(Text, nullable=True)
    created_by = Column(
        String(255),
        nullable=False,
        index=True,
    )
    is_active = Column(
        Boolean,
        nullable=False,
        server_default="true",
    )
    active_version_id = Column(
        UUID(as_uuid=False),
        ForeignKey(
            "schema_configuration_versions.id",
            name="fk_schema_configs_active_version",
            ondelete="SET NULL",
            use_alter=True,
        ),
        nullable=True,
        index=True,
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "created_by",
            "name",
            name=("uq_schema_configurations_created_by_name"),
        ),
    )

    versions = relationship(
        "SchemaConfigurationVersion",
        back_populates="configuration",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys=("SchemaConfigurationVersion.configuration_id"),
    )

    active_version = relationship(
        "SchemaConfigurationVersion",
        foreign_keys=[active_version_id],
        post_update=True,
    )


class SchemaConfigurationVersion(Base):
    """Immutable snapshot of a schema configuration."""

    __tablename__ = "schema_configuration_versions"

    id = Column(
        UUID(as_uuid=False),
        primary_key=True,
    )
    configuration_id = Column(
        UUID(as_uuid=False),
        ForeignKey(
            "schema_configurations.id",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )
    version_number = Column(
        Integer,
        nullable=False,
    )
    description = Column(Text, nullable=True)
    format = Column(
        String(16),
        nullable=False,
    )
    delimiter = Column(
        String(1),
        nullable=True,
    )
    has_header = Column(
        Boolean,
        nullable=False,
        server_default="true",
    )
    encoding = Column(
        String(50),
        nullable=False,
        server_default="utf-8",
    )
    validation_rules = Column(
        JSONB,
        nullable=False,
        default=list,
        server_default="[]",
    )
    transformations = Column(
        JSONB,
        nullable=False,
        default=list,
        server_default="[]",
    )
    is_active = Column(
        Boolean,
        nullable=False,
        server_default="true",
    )
    created_by = Column(
        String(255),
        nullable=False,
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "configuration_id",
            "version_number",
            name=("uq_schema_configuration_versions_configuration_version"),
        ),
        CheckConstraint(
            "version_number >= 1",
            name=("ck_schema_configuration_versions_version_positive"),
        ),
        CheckConstraint(
            ("format IN ('CSV', 'TSV', 'JSON', 'NDJSON')"),
            name=("ck_schema_configuration_versions_format"),
        ),
        CheckConstraint(
            (
                "(format = 'TSV' AND delimiter = "
                "E'\\t') OR "
                "(format = 'CSV' AND "
                "(delimiter IS NULL OR "
                "char_length(delimiter) = 1)) OR "
                "(format IN ('JSON', 'NDJSON') "
                "AND delimiter IS NULL)"
            ),
            name=("ck_schema_configuration_versions_delimiter"),
        ),
    )

    configuration = relationship(
        "SchemaConfiguration",
        back_populates="versions",
        foreign_keys=[configuration_id],
    )

    fields = relationship(
        "SchemaField",
        back_populates="configuration_version",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="SchemaField.position",
    )

    ingestion_jobs = relationship(
        "IngestionJob",
        back_populates="schema_configuration_version",
        passive_deletes=True,
    )


class SchemaField(Base):
    """Ordered source-to-target field mapping."""

    __tablename__ = "schema_fields"

    id = Column(Integer, primary_key=True)
    configuration_version_id = Column(
        UUID(as_uuid=False),
        ForeignKey(
            "schema_configuration_versions.id",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )
    position = Column(
        Integer,
        nullable=False,
    )
    source_name = Column(
        String(255),
        nullable=False,
    )
    target_name = Column(
        String(255),
        nullable=False,
    )
    data_type = Column(
        String(32),
        nullable=False,
    )
    required = Column(
        Boolean,
        nullable=False,
        server_default="false",
    )
    nullable = Column(
        Boolean,
        nullable=False,
        server_default="true",
    )

    __table_args__ = (
        UniqueConstraint(
            "configuration_version_id",
            "position",
            name=("uq_schema_fields_version_position"),
        ),
        UniqueConstraint(
            "configuration_version_id",
            "source_name",
            name=("uq_schema_fields_version_source"),
        ),
        UniqueConstraint(
            "configuration_version_id",
            "target_name",
            name=("uq_schema_fields_version_target"),
        ),
        CheckConstraint(
            "position >= 1",
            name="ck_schema_fields_position_positive",
        ),
        CheckConstraint(
            ("data_type IN ('string', 'integer', 'float', 'boolean')"),
            name="ck_schema_fields_data_type",
        ),
        CheckConstraint(
            "NOT required OR NOT nullable",
            name=("ck_schema_fields_required_not_nullable"),
        ),
    )

    configuration_version = relationship(
        "SchemaConfigurationVersion",
        back_populates="fields",
    )


class IngestionJob(Base):
    __tablename__ = "ingestion_jobs"

    skipped_records = Column(
        Integer,
        nullable=False,
        server_default="0",
    )

    target_profile_version_id = Column(
        UUID(as_uuid=False),
        ForeignKey(
            "target_profile_versions.id",
            name="fk_jobs_target_profile_version",
            ondelete="RESTRICT",
        ),
        nullable=True,
        index=True,
    )


    job_id = Column(
        UUID(as_uuid=False),
        primary_key=True,
    )
    file_id = Column(
        Integer,
        ForeignKey("file_assets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    schema_configuration_version_id = Column(
        UUID(as_uuid=False),
        ForeignKey(
            "schema_configuration_versions.id",
            name=("fk_ingestion_jobs_schema_configuration_version_id"),
            ondelete="RESTRICT",
        ),
        nullable=True,
        index=True,
    )
    status = Column(
        String(32),
        nullable=False,
        server_default="received",
    )
    total_records = Column(
        Integer,
        nullable=False,
        server_default="0",
    )
    processed_records = Column(
        Integer,
        nullable=False,
        server_default="0",
    )
    accepted_records = Column(
        Integer,
        nullable=False,
        server_default="0",
    )
    rejected_records = Column(
        Integer,
        nullable=False,
        server_default="0",
    )
    error_count = Column(
        Integer,
        nullable=False,
        server_default="0",
    )
    current_batch = Column(
        Integer,
        nullable=False,
        server_default="0",
    )
    retry_count = Column(
        Integer,
        nullable=False,
        server_default="0",
    )
    validation_config = Column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )
    accepted_output_location = Column(Text, nullable=True)
    rejected_output_location = Column(Text, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    error_message = Column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "skipped_records >= 0",
            name="ck_ingestion_jobs_skipped_records",
        ),
        CheckConstraint(
            (
                "status IN ("
                "'received', "
                "'queued', "
                "'running', "
                "'processing', "
                "'completed', "
                "'completed_with_errors', "
                "'failed'"
                ")"
            ),
            name="ck_ingestion_jobs_status",
        ),
        CheckConstraint(
            "total_records >= 0",
            name="ck_ingestion_jobs_total_records",
        ),
        CheckConstraint(
            "processed_records >= 0",
            name="ck_ingestion_jobs_processed_records",
        ),
        CheckConstraint(
            "accepted_records >= 0",
            name="ck_ingestion_jobs_accepted_records",
        ),
        CheckConstraint(
            "rejected_records >= 0",
            name="ck_ingestion_jobs_rejected_records",
        ),
        CheckConstraint(
            "error_count >= 0",
            name="ck_ingestion_jobs_error_count",
        ),
        CheckConstraint(
            "current_batch >= 0",
            name="ck_ingestion_jobs_current_batch",
        ),
        CheckConstraint(
            "retry_count >= 0",
            name="ck_ingestion_jobs_retry_count",
        ),
    )

    file_asset = relationship(
        "FileAsset",
        back_populates="jobs",
    )

    schema_configuration_version = relationship(
        "SchemaConfigurationVersion",
        back_populates="ingestion_jobs",
    )

    accepted_rows = relationship(
        "AcceptedRecord",
        back_populates="job",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    rejected_rows = relationship(
        "RejectedRecord",
        back_populates="job",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    checkpoints = relationship(
        "JobCheckpoint",
        back_populates="job",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    validation_errors = relationship(
        "ValidationError",
        back_populates="job",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    # Audit events must survive job deletion. PostgreSQL will set
    # audit_events.job_id to NULL instead of deleting the event.
    audit_events = relationship(
        "AuditEvent",
        back_populates="job",
        passive_deletes=True,
    )


class AcceptedRecord(Base):
    __tablename__ = "accepted_records"

    id = Column(Integer, primary_key=True)
    job_id = Column(
        UUID(as_uuid=False),
        ForeignKey("ingestion_jobs.job_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    row_number = Column(Integer, nullable=False)
    source_line = Column(Integer, nullable=True)
    batch_number = Column(Integer, nullable=True)
    record_data = Column(JSONB, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "row_number",
            name="uq_accepted_records_job_row",
        ),
        CheckConstraint(
            "row_number >= 1",
            name="ck_accepted_records_row_positive",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_accepted_records_source_line_positive",
        ),
        CheckConstraint(
            "batch_number IS NULL OR batch_number >= 1",
            name="ck_accepted_records_batch_positive",
        ),
    )

    job = relationship(
        "IngestionJob",
        back_populates="accepted_rows",
    )


class RejectedRecord(Base):
    __tablename__ = "rejected_records"

    id = Column(Integer, primary_key=True)
    job_id = Column(
        UUID(as_uuid=False),
        ForeignKey("ingestion_jobs.job_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    row_number = Column(Integer, nullable=False)
    source_line = Column(Integer, nullable=True)
    batch_number = Column(Integer, nullable=True)
    record_data = Column(JSONB, nullable=False)

    # Retained for compatibility with the existing Week 5 API.
    # Structured reasons are stored in validation_errors.
    error_reason = Column(Text, nullable=False)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "row_number",
            name="uq_rejected_records_job_row",
        ),
        CheckConstraint(
            "row_number >= 1",
            name="ck_rejected_records_row_positive",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_rejected_records_source_line_positive",
        ),
        CheckConstraint(
            "batch_number IS NULL OR batch_number >= 1",
            name="ck_rejected_records_batch_positive",
        ),
    )

    job = relationship(
        "IngestionJob",
        back_populates="rejected_rows",
    )

    validation_errors = relationship(
        "ValidationError",
        back_populates="rejected_record",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class JobCheckpoint(Base):
    __tablename__ = "job_checkpoints"

    skipped_records = Column(
        Integer,
        nullable=False,
        server_default="0",
    )

    id = Column(Integer, primary_key=True)
    job_id = Column(
        UUID(as_uuid=False),
        ForeignKey("ingestion_jobs.job_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    batch_number = Column(Integer, nullable=False)
    last_record_index = Column(Integer, nullable=False)
    last_source_line = Column(Integer, nullable=True)
    processed_records = Column(
        Integer,
        nullable=False,
        server_default="0",
    )
    accepted_records = Column(
        Integer,
        nullable=False,
        server_default="0",
    )
    rejected_records = Column(
        Integer,
        nullable=False,
        server_default="0",
    )
    error_count = Column(
        Integer,
        nullable=False,
        server_default="0",
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "skipped_records >= 0",
            name="ck_job_checkpoints_skipped_records",
        ),
        UniqueConstraint(
            "job_id",
            "batch_number",
            name="uq_job_checkpoints_job_batch",
        ),
        CheckConstraint(
            "batch_number >= 1",
            name="ck_job_checkpoints_batch_positive",
        ),
        CheckConstraint(
            "last_record_index >= 1",
            name="ck_job_checkpoints_record_positive",
        ),
        CheckConstraint(
            "last_source_line IS NULL OR last_source_line >= 1",
            name="ck_job_checkpoints_source_line_positive",
        ),
        CheckConstraint(
            "processed_records >= 0",
            name="ck_job_checkpoints_processed_records",
        ),
        CheckConstraint(
            "accepted_records >= 0",
            name="ck_job_checkpoints_accepted_records",
        ),
        CheckConstraint(
            "rejected_records >= 0",
            name="ck_job_checkpoints_rejected_records",
        ),
        CheckConstraint(
            "error_count >= 0",
            name="ck_job_checkpoints_error_count",
        ),
    )

    job = relationship(
        "IngestionJob",
        back_populates="checkpoints",
    )


class ValidationError(Base):
    __tablename__ = "validation_errors"

    id = Column(BigInteger, primary_key=True)
    job_id = Column(
        UUID(as_uuid=False),
        ForeignKey("ingestion_jobs.job_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    rejected_record_id = Column(
        Integer,
        ForeignKey("rejected_records.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    record_index = Column(Integer, nullable=False)
    source_line = Column(Integer, nullable=True)
    field_path = Column(String(500), nullable=True)
    reason_code = Column(String(100), nullable=False)
    message = Column(Text, nullable=False)
    value_preview = Column(Text, nullable=True)

    # Deterministic key prevents the same reason from being inserted
    # twice when Celery retries an already committed batch.
    error_key = Column(String(64), nullable=False)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "error_key",
            name="uq_validation_errors_job_error_key",
        ),
        CheckConstraint(
            "record_index >= 1",
            name="ck_validation_errors_record_positive",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_validation_errors_source_line_positive",
        ),
    )

    job = relationship(
        "IngestionJob",
        back_populates="validation_errors",
    )

    rejected_record = relationship(
        "RejectedRecord",
        back_populates="validation_errors",
    )


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id = Column(BigInteger, primary_key=True)
    job_id = Column(
        UUID(as_uuid=False),
        ForeignKey(
            "ingestion_jobs.job_id",
            ondelete="SET NULL",
        ),
        nullable=True,
        index=True,
    )
    actor = Column(String(255), nullable=False)
    action = Column(String(100), nullable=False)
    event_details = Column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    job = relationship(
        "IngestionJob",
        back_populates="audit_events",
    )

class TargetProfileModel(Base):
    """Named destination profile available to authorized users."""

    __tablename__ = "target_profiles"

    id = Column(UUID(as_uuid=False), primary_key=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    created_by = Column(String(255), nullable=False, index=True)
    is_active = Column(
        Boolean,
        nullable=False,
        server_default="true",
    )
    active_version_id = Column(
        UUID(as_uuid=False),
        ForeignKey(
            "target_profile_versions.id",
            name="fk_target_profiles_active_version",
            ondelete="RESTRICT",
            use_alter=True,
        ),
        nullable=True,
        index=True,
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "created_by",
            "name",
            name="uq_target_profiles_creator_name",
        ),
        CheckConstraint(
            "char_length(trim(name)) > 0",
            name="ck_target_profiles_name",
        ),
    )

    versions = relationship(
        "TargetProfileVersionModel",
        back_populates="profile",
        foreign_keys="TargetProfileVersionModel.profile_id",
        passive_deletes=True,
    )

    active_version = relationship(
        "TargetProfileVersionModel",
        foreign_keys=[active_version_id],
        post_update=True,
    )


class TargetProfileVersionModel(Base):
    """Versioned destination definition used by ingestion jobs."""

    __tablename__ = "target_profile_versions"

    id = Column(UUID(as_uuid=False), primary_key=True)
    profile_id = Column(
        UUID(as_uuid=False),
        ForeignKey(
            "target_profiles.id",
            name="fk_target_versions_profile",
            ondelete="RESTRICT",
        ),
        nullable=False,
        index=True,
    )
    version = Column(Integer, nullable=False)

    # A fixed application-supported destination key.
    # This must never be interpolated directly into SQL.
    target_kind = Column(String(100), nullable=False)

    # Explicit parsing instructions, independent of local folder paths.
    source_format = Column(String(16), nullable=False)
    extraction_config = Column(
        JSONB,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    # Profile definitions only. Scientific rows will use typed tables.
    fields = Column(JSONB, nullable=False)
    mappings = Column(
        JSONB,
        nullable=False,
        default=list,
        server_default="[]",
    )
    validation_rules = Column(
        JSONB,
        nullable=False,
        default=list,
        server_default="[]",
    )

    is_active = Column(
        Boolean,
        nullable=False,
        server_default="true",
    )
    created_by = Column(String(255), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        UniqueConstraint(
            "profile_id",
            "version",
            name="uq_target_versions_profile_version",
        ),
        CheckConstraint(
            "version >= 1",
            name="ck_target_versions_positive",
        ),
        CheckConstraint(
            "source_format IN ('CSV', 'TSV', 'JSON', 'NDJSON')",
            name="ck_target_versions_format",
        ),
        CheckConstraint(
            "char_length(trim(target_kind)) > 0",
            name="ck_target_versions_kind",
        ),
        CheckConstraint(
            "jsonb_typeof(fields) = 'array' "
            "AND fields <> '[]'::jsonb",
            name="ck_target_versions_fields",
        ),
        CheckConstraint(
            "jsonb_typeof(mappings) = 'array'",
            name="ck_target_versions_mappings",
        ),
        CheckConstraint(
            "jsonb_typeof(validation_rules) = 'array'",
            name="ck_target_versions_rules",
        ),
        CheckConstraint(
            "jsonb_typeof(extraction_config) = 'object'",
            name="ck_target_versions_extraction",
        ),
    )

    profile = relationship(
        "TargetProfileModel",
        back_populates="versions",
        foreign_keys=[profile_id],
    )


class TypedSourceRowMixin:
    """Lineage shared by typed scientific source observations."""

    id = Column(BigInteger, primary_key=True)
    job_id = Column(
        UUID(as_uuid=False),
        ForeignKey("ingestion_jobs.job_id", ondelete="CASCADE"),
        nullable=False,
    )
    schema_configuration_version_id = Column(
        UUID(as_uuid=False),
        ForeignKey(
            "schema_configuration_versions.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    target_profile_version_id = Column(
        UUID(as_uuid=False),
        ForeignKey(
            "target_profile_versions.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    source_record_number = Column(BigInteger, nullable=False)
    source_line = Column(BigInteger, nullable=True)
    batch_number = Column(Integer, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class GeneSummaryRecord(TypedSourceRowMixin, Base):
    __tablename__ = "target_gene_summary"

    gene_symbol = Column(Text, nullable=False)
    cluster_label = Column(Text, nullable=False)
    phenotype = Column(Text, nullable=False)
    mean_bg = Column(Numeric(), nullable=True)
    cov_cluster = Column(Numeric(), nullable=True)
    beta_g = Column(Numeric(), nullable=True)
    std_err = Column(Numeric(), nullable=True)
    scaled_bg = Column(Numeric(), nullable=True)
    log_pvalue = Column(Numeric(), nullable=True)
    zscore = Column(Numeric(), nullable=True)
    wes_beta = Column(Numeric(), nullable=True)
    wes_se = Column(Numeric(), nullable=True)
    wes_zscore = Column(Numeric(), nullable=True)
    cpu_time = Column(Numeric(), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "source_record_number",
            name="uq_target_gene_summary_job_record",
        ),
        CheckConstraint(
            "source_record_number >= 1",
            name="ck_target_gene_summary_record",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_target_gene_summary_line",
        ),
        CheckConstraint(
            "batch_number >= 1",
            name="ck_target_gene_summary_batch",
        ),
    )


class ClusterTraitRecord(TypedSourceRowMixin, Base):
    __tablename__ = "target_cluster_trait"

    gene_symbol = Column(Text, nullable=False)
    cluster_label = Column(Text, nullable=False)
    phenotype = Column(Text, nullable=False)
    log_pvalue = Column(Numeric(), nullable=True)
    beta_g = Column(Numeric(), nullable=True)
    scaled_bg = Column(Numeric(), nullable=True)
    mean_cluster = Column(Numeric(), nullable=True)
    cov_cluster = Column(Numeric(), nullable=True)
    zscore = Column(Numeric(), nullable=True)
    std_err = Column(Numeric(), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "source_record_number",
            name="uq_target_cluster_trait_job_record",
        ),
        CheckConstraint(
            "source_record_number >= 1",
            name="ck_target_cluster_trait_record",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_target_cluster_trait_line",
        ),
        CheckConstraint(
            "batch_number >= 1",
            name="ck_target_cluster_trait_batch",
        ),
    )


class ClusterVariantTraitRecord(TypedSourceRowMixin, Base):
    __tablename__ = "target_cluster_variant_trait"

    gene_symbol = Column(Text, nullable=False)
    chromosome = Column(Text, nullable=True)
    cluster_label = Column(Text, nullable=False)
    phenotype = Column(Text, nullable=False)
    snp = Column(Text, nullable=False)
    position = Column(BigInteger, nullable=False)
    pi = Column(Numeric(), nullable=True)
    standard_beta_hat = Column(Numeric(), nullable=False)
    beta_hat = Column(Numeric(), nullable=False)
    k = Column(Numeric(), nullable=True)
    scaled_k = Column(Numeric(), nullable=True)
    psi = Column(Numeric(), nullable=True)
    k_psi_bg = Column(Numeric(), nullable=True)
    beta = Column(Numeric(), nullable=True)
    beta_std = Column(Numeric(), nullable=True)
    beta_over_k = Column(Numeric(), nullable=True)
    scaled_beta = Column(Numeric(), nullable=True)
    beta_hat_from_ld = Column(Numeric(), nullable=True)
    std_err = Column(Numeric(), nullable=True)
    sample_size = Column(Numeric(), nullable=False)
    sample_size_source = Column(Text, nullable=False)
    pval = Column(Numeric(), nullable=False)
    pip = Column(Numeric(), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "source_record_number",
            name="uq_target_cluster_variant_trait_job_record",
        ),
        CheckConstraint(
            "source_record_number >= 1",
            name="ck_target_cluster_variant_trait_record",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_target_cluster_variant_trait_line",
        ),
        CheckConstraint(
            "batch_number >= 1",
            name="ck_target_cluster_variant_trait_batch",
        ),
    )


class HugeCommonRecord(TypedSourceRowMixin, Base):
    __tablename__ = "target_huge_common"

    gene_symbol = Column(Text, nullable=False)
    chromosome = Column(Text, nullable=False)
    start_position = Column(BigInteger, nullable=False)
    end_position = Column(BigInteger, nullable=False)
    ensembl_id = Column(Text, nullable=False)
    phenotype = Column(Text, nullable=False)
    bf_common = Column(Numeric(), nullable=False)
    causal_variant_id = Column(Text, nullable=True)
    causal_pvalue = Column(Numeric(), nullable=True)
    consequence_impact = Column(Text, nullable=True)
    consequence_gene_id = Column(Text, nullable=True)
    nearest_gene_id = Column(Text, nullable=True)
    causal_coding = Column(Boolean, nullable=True)
    causal_nearest = Column(Boolean, nullable=True)
    causal_gwas = Column(Boolean, nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "source_record_number",
            name="uq_target_huge_common_job_record",
        ),
        CheckConstraint(
            "source_record_number >= 1",
            name="ck_target_huge_common_record",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_target_huge_common_line",
        ),
        CheckConstraint(
            "batch_number >= 1",
            name="ck_target_huge_common_batch",
        ),
    )


class GeneIdentifierMappingRecord(TypedSourceRowMixin, Base):
    __tablename__ = "target_gene_identifier_mapping"

    chromosome = Column(Text, nullable=False)
    start_position = Column(BigInteger, nullable=False)
    end_position = Column(BigInteger, nullable=False)
    gene_symbol = Column(Text, nullable=False)
    ensembl_id = Column(Text, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "source_record_number",
            name="uq_target_gene_identifier_mapping_job_record",
        ),
        CheckConstraint(
            "source_record_number >= 1",
            name="ck_target_gene_identifier_mapping_record",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_target_gene_identifier_mapping_line",
        ),
        CheckConstraint(
            "batch_number >= 1",
            name="ck_target_gene_identifier_mapping_batch",
        ),
    )


class HugeRareRecord(TypedSourceRowMixin, Base):
    __tablename__ = "target_huge_rare"

    gene_symbol = Column(Text, nullable=False)
    phenotype = Column(Text, nullable=False)
    pvalue = Column(Numeric(), nullable=False)
    beta = Column(Numeric(), nullable=False)
    z = Column(Numeric(), nullable=False)
    std_err = Column(Numeric(), nullable=False)
    v = Column(Numeric(), nullable=False)
    bf_rare = Column(Numeric(), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "source_record_number",
            name="uq_target_huge_rare_job_record",
        ),
        CheckConstraint(
            "source_record_number >= 1",
            name="ck_target_huge_rare_record",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_target_huge_rare_line",
        ),
        CheckConstraint(
            "batch_number >= 1",
            name="ck_target_huge_rare_batch",
        ),
    )



class SkippedSourceRecord(TypedSourceRowMixin, Base):
    """Source records deliberately skipped by an approved profile rule."""

    __tablename__ = "skipped_source_records"

    reason_code = Column(String(100), nullable=False)
    message = Column(Text, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "source_record_number",
            name="uq_skipped_source_job_record",
        ),
        CheckConstraint(
            "source_record_number >= 1",
            name="ck_skipped_source_record",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_skipped_source_line",
        ),
        CheckConstraint(
            "batch_number >= 1",
            name="ck_skipped_source_batch",
        ),
    )


class UserAccount(Base):
    """Local user account with securely hashed credentials."""

    __tablename__ = "user_accounts"

    id = Column(Integer, primary_key=True)

    username = Column(
        String(255),
        nullable=False,
        unique=True,
        index=True,
    )

    password_hash = Column(
        String(255),
        nullable=False,
    )

    role = Column(
        String(16),
        nullable=False,
    )

    is_active = Column(
        Boolean,
        nullable=False,
        server_default="true",
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        CheckConstraint(
            "role IN ('ADMIN', 'VIEWER')",
            name="ck_user_accounts_role",
        ),
    )


class GoogleOAuthConnection(Base):
    """Per-user Google OAuth connection for Drive access."""

    __tablename__ = "google_oauth_connections"

    id = Column(Integer, primary_key=True)

    user_account_id = Column(
        Integer,
        ForeignKey(
            "user_accounts.id",
            ondelete="CASCADE",
        ),
        nullable=False,
        unique=True,
        index=True,
    )

    google_subject = Column(
        String(255),
        nullable=True,
    )

    encrypted_refresh_token = Column(
        Text,
        nullable=False,
    )

    scopes = Column(
        Text,
        nullable=False,
    )

    is_active = Column(
        Boolean,
        nullable=False,
        server_default="true",
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )



class GoogleOAuthState(Base):
    """Single-use server-side state for Google OAuth redirects."""

    __tablename__ = "google_oauth_states"

    id = Column(Integer, primary_key=True)

    user_account_id = Column(
        Integer,
        ForeignKey(
            "user_accounts.id",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )

    state_digest = Column(
        String(64),
        nullable=False,
        unique=True,
        index=True,
    )

    expires_at = Column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )

    used_at = Column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class GwasSummaryRecord(TypedSourceRowMixin, Base):
    """One source GWAS summary-statistics observation."""

    __tablename__ = "target_gwas_summary"

    chromosome = Column(Text, nullable=False)
    position = Column(BigInteger, nullable=False)
    reference_allele = Column(Text, nullable=False)
    alternate_allele = Column(Text, nullable=False)
    variant_id = Column(Text, nullable=False)
    phenotype = Column(Text, nullable=False)
    beta = Column(Numeric(), nullable=True)
    sample_size = Column(Numeric(), nullable=True)
    sample_size_source = Column(Text, nullable=True)
    pvalue = Column(Numeric(), nullable=True)
    std_err = Column(Numeric(), nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "job_id",
            "source_record_number",
            name="uq_target_gwas_summary_job_record",
        ),
        CheckConstraint(
            "source_record_number >= 1",
            name="ck_target_gwas_summary_record",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_target_gwas_summary_line",
        ),
        CheckConstraint(
            "batch_number >= 1",
            name="ck_target_gwas_summary_batch",
        ),
        CheckConstraint(
            "position >= 1",
            name="ck_target_gwas_summary_position",
        ),
    )


class GeneAnnotationRecord(TypedSourceRowMixin, Base):
    """One supplied gene annotation, including source extraction failures."""

    __tablename__ = "target_gene_annotations"

    source_gene_key = Column(Text, nullable=False)
    gene_symbol = Column(Text, nullable=False)
    source_base_url = Column(Text, nullable=False)
    extracted_at_unix = Column(BigInteger, nullable=False)
    function_summary = Column(Text, nullable=True)
    uniprot_accession = Column(Text, nullable=True)
    source_error = Column(Text, nullable=True)

    alternative_names = Column(ARRAY(Text()), nullable=True)
    gene_sources = Column(ARRAY(Text()), nullable=True)
    coding_sequence = Column(Text, nullable=True)
    length_bp = Column(BigInteger, nullable=True)
    source_assembly = Column(Text, nullable=True)
    ensembl_gene_id = Column(Text, nullable=True)
    hgnc_id = Column(Text, nullable=True)
    entrezgene = Column(Text, nullable=True)
    raw_info_text = Column(Text, nullable=True)

    # Preserve the distinction between absent fields and explicit null values.
    record_fields_present = Column(ARRAY(Text()), nullable=False)
    info_fields_present = Column(ARRAY(Text()), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "job_id", "source_record_number",
            name="uq_gene_annotations_job_record",
        ),
        UniqueConstraint(
            "job_id", "source_gene_key",
            name="uq_gene_annotations_job_key",
        ),
        CheckConstraint(
            "source_record_number >= 1",
            name="ck_gene_annotations_record",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_gene_annotations_line",
        ),
        CheckConstraint(
            "batch_number >= 1",
            name="ck_gene_annotations_batch",
        ),
        CheckConstraint(
            "extracted_at_unix >= 0",
            name="ck_gene_annotations_extracted",
        ),
        CheckConstraint(
            "length_bp IS NULL OR length_bp >= 0",
            name="ck_gene_annotations_length",
        ),
    )


class NearestGeneRecord(TypedSourceRowMixin, Base):
    """One supplied nearest-gene association with source lineage."""

    __tablename__ = "target_nearest_genes"

    variant_id = Column(Text, nullable=False)
    ensembl_gene_id = Column(Text, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "job_id", "source_record_number",
            name="uq_nearest_genes_job_record",
        ),
        CheckConstraint(
            "source_record_number >= 1",
            name="ck_nearest_genes_record",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_nearest_genes_line",
        ),
        CheckConstraint(
            "batch_number >= 1",
            name="ck_nearest_genes_batch",
        ),
        CheckConstraint(
            "char_length(trim(variant_id)) > 0",
            name="ck_nearest_genes_variant",
        ),
        CheckConstraint(
            "char_length(trim(ensembl_gene_id)) > 0",
            name="ck_nearest_genes_gene",
        ),
    )


class WesGeneRecord(TypedSourceRowMixin, Base):
    """One accepted source-level WES observation."""

    __tablename__ = "target_wes_genes"

    source_name = Column(Text, nullable=False)
    phenotype = Column(Text, nullable=False)
    gene_symbol = Column(Text, nullable=False)
    pvalue = Column(Numeric(), nullable=False)
    beta = Column(Numeric(), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "job_id", "source_record_number",
            name="uq_wes_genes_job_record",
        ),
        CheckConstraint(
            "source_record_number >= 1", name="ck_wes_genes_record",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_wes_genes_line",
        ),
        CheckConstraint(
            "batch_number >= 1", name="ck_wes_genes_batch",
        ),
        CheckConstraint(
            "char_length(trim(source_name)) > 0",
            name="ck_wes_genes_source",
        ),
        CheckConstraint(
            "char_length(trim(phenotype)) > 0",
            name="ck_wes_genes_phenotype",
        ),
        CheckConstraint(
            "char_length(trim(gene_symbol)) > 0",
            name="ck_wes_genes_gene",
        ),
    )


class WesMaskRecord(Base):
    """An ordered mask observation belonging to one WES parent."""

    __tablename__ = "target_wes_masks"

    id = Column(BigInteger, primary_key=True)
    parent_id = Column(
        BigInteger,
        ForeignKey("target_wes_genes.id", ondelete="CASCADE"),
        nullable=False,
    )
    mask_index = Column(Integer, nullable=False)
    mask_label = Column(Text, nullable=False)
    pvalue = Column(Numeric(), nullable=False)
    beta = Column(Numeric(), nullable=False)
    std_err = Column(Numeric(), nullable=False)
    sample_size = Column(BigInteger, nullable=False)
    combined_af = Column(Numeric(), nullable=False)
    single_variants = Column(BigInteger, nullable=False)
    passing_variants = Column(BigInteger, nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "parent_id", "mask_index",
            name="uq_wes_masks_parent_index",
        ),
        CheckConstraint(
            "mask_index >= 1", name="ck_wes_masks_index",
        ),
        CheckConstraint(
            "char_length(trim(mask_label)) > 0",
            name="ck_wes_masks_label",
        ),
        CheckConstraint(
            "sample_size >= 0", name="ck_wes_masks_sample_size",
        ),
        CheckConstraint(
            "single_variants >= 0", name="ck_wes_masks_single_variants",
        ),
        CheckConstraint(
            "passing_variants >= 0", name="ck_wes_masks_passing_variants",
        ),
    )


class BurdenBinningRecord(TypedSourceRowMixin, Base):
    """One supplied variant-gene-transcript burden-bin annotation."""

    __tablename__ = "target_burden_binning"

    variant_id = Column(Text, nullable=False)
    ensembl_gene_id = Column(Text, nullable=False)
    gene_symbol = Column(Text, nullable=False)
    transcript_id = Column(Text, nullable=False)
    impact = Column(Text, nullable=False)
    burden_bin_id = Column(Text, nullable=False)
    datatype = Column(Text, nullable=False)
    consequence_terms = Column(ARRAY(Text()), nullable=False)

    polyphen2_hdiv_pred = Column(Text, nullable=True)
    polyphen2_hvar_pred = Column(Text, nullable=True)
    provean_pred = Column(Text, nullable=True)
    sift_pred = Column(Text, nullable=True)
    mutationtaster_pred = Column(Text, nullable=True)
    lrt_pred = Column(Text, nullable=True)
    metalr_pred = Column(Text, nullable=True)
    fathmm_pred = Column(Text, nullable=True)
    fathmm_mkl_coding_pred = Column(Text, nullable=True)
    metasvm_pred = Column(Text, nullable=True)
    protein_change = Column(Text, nullable=True)
    lof = Column(Text, nullable=True)

    eigen_pc_raw_coding_rankscore = Column(Numeric(), nullable=True)
    dann_rankscore = Column(Numeric(), nullable=True)
    vest4_rankscore = Column(Numeric(), nullable=True)
    cadd_raw_rankscore = Column(Numeric(), nullable=True)
    mcap_score = Column(Numeric(), nullable=True)
    gnomad_genomes_popmax_af = Column(Numeric(), nullable=True)
    maf = Column(Numeric(), nullable=True)

    record_fields_present = Column(ARRAY(Text()), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "job_id", "source_record_number",
            name="uq_burden_binning_job_record",
        ),
        CheckConstraint(
            "source_record_number >= 1", name="ck_burden_binning_record",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_burden_binning_line",
        ),
        CheckConstraint(
            "batch_number >= 1", name="ck_burden_binning_batch",
        ),
    )


class LdscGeneticCorrelationRecord(TypedSourceRowMixin, Base):
    """One supplied directional phenotype-pair correlation observation."""

    __tablename__ = "target_ldsc_genetic_correlation"

    phenotype = Column(Text, nullable=False)
    other_phenotype = Column(Text, nullable=False)
    ancestry = Column(Text, nullable=False)
    project = Column(Text, nullable=False)
    rg = Column(Numeric(), nullable=False)
    std_err = Column(Numeric(), nullable=False)
    pvalue = Column(Numeric(), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "job_id", "source_record_number",
            name="uq_ldsc_gc_job_record",
        ),
        CheckConstraint(
            "source_record_number >= 1", name="ck_ldsc_gc_record",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_ldsc_gc_line",
        ),
        CheckConstraint(
            "batch_number >= 1", name="ck_ldsc_gc_batch",
        ),
        CheckConstraint(
            "char_length(trim(phenotype)) > 0",
            name="ck_ldsc_gc_phenotype",
        ),
        CheckConstraint(
            "char_length(trim(other_phenotype)) > 0",
            name="ck_ldsc_gc_other_phenotype",
        ),
        CheckConstraint(
            "char_length(trim(ancestry)) > 0",
            name="ck_ldsc_gc_ancestry",
        ),
        CheckConstraint(
            "char_length(trim(project)) > 0",
            name="ck_ldsc_gc_project",
        ),
    )


class LdscPartitionedHeritabilityRecord(TypedSourceRowMixin, Base):
    """One supplied LDSC annotation-context heritability observation."""

    __tablename__ = "target_ldsc_partitioned_heritability"

    phenotype = Column(Text, nullable=False)
    annotation = Column(Text, nullable=False)
    tissue = Column(Text, nullable=False)
    biosample = Column(Text, nullable=True)
    ancestry = Column(Text, nullable=False)

    snps = Column(Numeric(), nullable=False)
    h2_beta = Column(Numeric(), nullable=False)
    h2_std_err = Column(Numeric(), nullable=False)
    enrichment_beta = Column(Numeric(), nullable=False)
    enrichment_std_err = Column(Numeric(), nullable=False)
    coefficient_beta = Column(Numeric(), nullable=False)
    coefficient_std_err = Column(Numeric(), nullable=False)
    diff_beta = Column(Numeric(), nullable=False)
    diff_std_err = Column(Numeric(), nullable=False)
    pvalue = Column(Numeric(), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "job_id", "source_record_number",
            name="uq_ldsc_ph_job_record",
        ),
        CheckConstraint(
            "source_record_number >= 1", name="ck_ldsc_ph_record",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_ldsc_ph_line",
        ),
        CheckConstraint(
            "batch_number >= 1", name="ck_ldsc_ph_batch",
        ),
        CheckConstraint(
            "char_length(trim(phenotype)) > 0",
            name="ck_ldsc_ph_phenotype",
        ),
        CheckConstraint(
            "char_length(trim(annotation)) > 0",
            name="ck_ldsc_ph_annotation",
        ),
        CheckConstraint(
            "char_length(trim(tissue)) > 0",
            name="ck_ldsc_ph_tissue",
        ),
        CheckConstraint(
            "char_length(trim(ancestry)) > 0",
            name="ck_ldsc_ph_ancestry",
        ),
    )


class MetaAnalysisFieldsMixin:
    """Shared supplied statistics and explicit ancestry context."""

    variant_id = Column(Text, nullable=False)
    chromosome = Column(Text, nullable=False)
    position = Column(BigInteger, nullable=False)
    reference_allele = Column(Text, nullable=False)
    alternate_allele = Column(Text, nullable=False)
    phenotype = Column(Text, nullable=False)
    ancestry = Column(Text, nullable=False)
    meta_type_context = Column(Text, nullable=False)
    beta = Column(Numeric(), nullable=False)
    std_err = Column(Numeric(), nullable=False)
    pvalue = Column(Numeric(), nullable=False)
    sample_size = Column(Numeric(), nullable=False)
    sample_size_source = Column(Text, nullable=False)


class MetaAnalysisSpecificRecord(
    MetaAnalysisFieldsMixin, TypedSourceRowMixin, Base
):
    __tablename__ = "target_meta_analysis_specific"

    __table_args__ = (
        UniqueConstraint(
            "job_id", "source_record_number",
            name="uq_meta_specific_job_record",
        ),
        CheckConstraint(
            "source_record_number >= 1", name="ck_meta_specific_record",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_meta_specific_line",
        ),
        CheckConstraint(
            "batch_number >= 1", name="ck_meta_specific_batch",
        ),
        CheckConstraint(
            "position >= 1", name="ck_meta_specific_position",
        ),
    )


class MetaAnalysisClumpedRecord(
    MetaAnalysisFieldsMixin, TypedSourceRowMixin, Base
):
    __tablename__ = "target_meta_analysis_clumped"

    clump_label = Column(BigInteger, nullable=False)
    clump_start = Column(BigInteger, nullable=False)
    clump_end = Column(BigInteger, nullable=False)
    freq_type = Column(Text, nullable=False)
    in_meta_types = Column(Text, nullable=False)
    meta_type = Column(Text, nullable=False)
    param_type = Column(Text, nullable=False)
    lead_snp = Column(Boolean, nullable=False)
    alignment = Column(Numeric(), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "job_id", "source_record_number",
            name="uq_meta_clumped_job_record",
        ),
        CheckConstraint(
            "source_record_number >= 1", name="ck_meta_clumped_record",
        ),
        CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_meta_clumped_line",
        ),
        CheckConstraint(
            "batch_number >= 1", name="ck_meta_clumped_batch",
        ),
        CheckConstraint(
            "position >= 1", name="ck_meta_clumped_position",
        ),
        CheckConstraint(
            "clump_start >= 1 AND clump_end >= clump_start",
            name="ck_meta_clumped_bounds",
        ),
    )



class IngestionSubmission(Base):
    __tablename__ = "ingestion_submissions"

    id = Column(UUID(as_uuid=False), primary_key=True)
    submitted_by = Column(String(255), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class IngestionSubmissionFile(Base):
    __tablename__ = "ingestion_submission_files"

    id = Column(UUID(as_uuid=False), primary_key=True)
    submission_id = Column(
        UUID(as_uuid=False),
        ForeignKey("ingestion_submissions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source = Column(String(16), nullable=False)
    original_filename = Column(String(255), nullable=True)
    drive_file_id = Column(String(255), nullable=True)
    intake_status = Column(String(32), nullable=False, server_default="pending")
    error_code = Column(String(64), nullable=True)
    file_asset_id = Column(
        Integer,
        ForeignKey("file_assets.id", ondelete="SET NULL"),
        nullable=True,
    )
    ingestion_job_id = Column(
        UUID(as_uuid=False),
        ForeignKey("ingestion_jobs.job_id", ondelete="SET NULL"),
        nullable=True,
    )

    schema_configuration_version_id = Column(
        UUID(as_uuid=False),
        ForeignKey(
            "schema_configuration_versions.id",
            name="fk_submission_files_schema_version",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    target_profile_version_id = Column(
        UUID(as_uuid=False),
        ForeignKey(
            "target_profile_versions.id",
            name="fk_submission_files_target_version",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint(
            "source IN ('local', 'google_drive')",
            name="ck_ingestion_submission_files_source",
        ),
    )
