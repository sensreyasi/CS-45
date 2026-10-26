from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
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
