"""add week 6 provenance and checkpoints

Revision ID: a1352cd1a644
Revises: 06a66b5e483e
Create Date: 2026-09-14 13:20:42.861063

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "a1352cd1a644"
down_revision: Union[str, None] = "06a66b5e483e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "dataset_versions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("dataset_id", sa.Integer(), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column(
            "checksum_sha256",
            sa.String(length=64),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "version_number >= 1",
            name="ck_dataset_versions_version_positive",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "dataset_id",
            "version_number",
            name="uq_dataset_versions_dataset_version",
        ),
    )
    op.create_index(
        op.f("ix_dataset_versions_checksum_sha256"),
        "dataset_versions",
        ["checksum_sha256"],
        unique=False,
    )
    op.create_index(
        op.f("ix_dataset_versions_dataset_id"),
        "dataset_versions",
        ["dataset_id"],
        unique=False,
    )

    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column(
            "job_id",
            sa.UUID(as_uuid=False),
            nullable=True,
        ),
        sa.Column(
            "actor",
            sa.String(length=255),
            nullable=False,
        ),
        sa.Column(
            "action",
            sa.String(length=100),
            nullable=False,
        ),
        sa.Column(
            "event_details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["ingestion_jobs.job_id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_audit_events_job_id"),
        "audit_events",
        ["job_id"],
        unique=False,
    )

    op.create_table(
        "job_checkpoints",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "job_id",
            sa.UUID(as_uuid=False),
            nullable=False,
        ),
        sa.Column("batch_number", sa.Integer(), nullable=False),
        sa.Column(
            "last_record_index",
            sa.Integer(),
            nullable=False,
        ),
        sa.Column(
            "last_source_line",
            sa.Integer(),
            nullable=True,
        ),
        sa.Column(
            "processed_records",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "accepted_records",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "rejected_records",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "error_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "accepted_records >= 0",
            name="ck_job_checkpoints_accepted_records",
        ),
        sa.CheckConstraint(
            "batch_number >= 1",
            name="ck_job_checkpoints_batch_positive",
        ),
        sa.CheckConstraint(
            "error_count >= 0",
            name="ck_job_checkpoints_error_count",
        ),
        sa.CheckConstraint(
            "last_record_index >= 1",
            name="ck_job_checkpoints_record_positive",
        ),
        sa.CheckConstraint(
            (
                "last_source_line IS NULL "
                "OR last_source_line >= 1"
            ),
            name="ck_job_checkpoints_source_line_positive",
        ),
        sa.CheckConstraint(
            "processed_records >= 0",
            name="ck_job_checkpoints_processed_records",
        ),
        sa.CheckConstraint(
            "rejected_records >= 0",
            name="ck_job_checkpoints_rejected_records",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["ingestion_jobs.job_id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "job_id",
            "batch_number",
            name="uq_job_checkpoints_job_batch",
        ),
    )
    op.create_index(
        op.f("ix_job_checkpoints_job_id"),
        "job_checkpoints",
        ["job_id"],
        unique=False,
    )

    op.create_table(
        "validation_errors",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column(
            "job_id",
            sa.UUID(as_uuid=False),
            nullable=False,
        ),
        sa.Column(
            "rejected_record_id",
            sa.Integer(),
            nullable=True,
        ),
        sa.Column("record_index", sa.Integer(), nullable=False),
        sa.Column("source_line", sa.Integer(), nullable=True),
        sa.Column(
            "field_path",
            sa.String(length=500),
            nullable=True,
        ),
        sa.Column(
            "reason_code",
            sa.String(length=100),
            nullable=False,
        ),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("value_preview", sa.Text(), nullable=True),
        sa.Column(
            "error_key",
            sa.String(length=64),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "record_index >= 1",
            name="ck_validation_errors_record_positive",
        ),
        sa.CheckConstraint(
            "source_line IS NULL OR source_line >= 1",
            name="ck_validation_errors_source_line_positive",
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["ingestion_jobs.job_id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["rejected_record_id"],
            ["rejected_records.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "job_id",
            "error_key",
            name="uq_validation_errors_job_error_key",
        ),
    )
    op.create_index(
        op.f("ix_validation_errors_job_id"),
        "validation_errors",
        ["job_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_validation_errors_rejected_record_id"),
        "validation_errors",
        ["rejected_record_id"],
        unique=False,
    )

    op.add_column(
        "accepted_records",
        sa.Column("source_line", sa.Integer(), nullable=True),
    )
    op.add_column(
        "accepted_records",
        sa.Column("batch_number", sa.Integer(), nullable=True),
    )
    op.create_unique_constraint(
        "uq_accepted_records_job_row",
        "accepted_records",
        ["job_id", "row_number"],
    )
    op.create_check_constraint(
        "ck_accepted_records_batch_positive",
        "accepted_records",
        "batch_number IS NULL OR batch_number >= 1",
    )
    op.create_check_constraint(
        "ck_accepted_records_row_positive",
        "accepted_records",
        "row_number >= 1",
    )
    op.create_check_constraint(
        "ck_accepted_records_source_line_positive",
        "accepted_records",
        "source_line IS NULL OR source_line >= 1",
    )

    op.add_column(
        "datasets",
        sa.Column("owner", sa.String(length=255), nullable=True),
    )

    op.add_column(
        "file_assets",
        sa.Column(
            "dataset_version_id",
            sa.Integer(),
            nullable=True,
        ),
    )
    op.add_column(
        "file_assets",
        sa.Column(
            "source_format",
            sa.String(length=16),
            server_default="csv",
            nullable=False,
        ),
    )
    op.add_column(
        "file_assets",
        sa.Column(
            "parser_version",
            sa.String(length=50),
            server_default="csv-v1",
            nullable=False,
        ),
    )
    op.create_index(
        op.f("ix_file_assets_dataset_version_id"),
        "file_assets",
        ["dataset_version_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_file_assets_dataset_version_id_dataset_versions",
        "file_assets",
        "dataset_versions",
        ["dataset_version_id"],
        ["id"],
        ondelete="SET NULL",
    )

    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "processed_records",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "error_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "current_batch",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "retry_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "validation_config",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "accepted_output_location",
            sa.Text(),
            nullable=True,
        ),
    )
    op.add_column(
        "ingestion_jobs",
        sa.Column(
            "rejected_output_location",
            sa.Text(),
            nullable=True,
        ),
    )

    op.drop_constraint(
        "ck_ingestion_jobs_status",
        "ingestion_jobs",
        type_="check",
    )
    op.alter_column(
        "ingestion_jobs",
        "status",
        existing_type=sa.VARCHAR(length=20),
        type_=sa.String(length=32),
        existing_nullable=False,
        existing_server_default=sa.text(
            "'received'::character varying"
        ),
    )
    op.create_check_constraint(
        "ck_ingestion_jobs_status",
        "ingestion_jobs",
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
    )
    op.create_check_constraint(
        "ck_ingestion_jobs_current_batch",
        "ingestion_jobs",
        "current_batch >= 0",
    )
    op.create_check_constraint(
        "ck_ingestion_jobs_error_count",
        "ingestion_jobs",
        "error_count >= 0",
    )
    op.create_check_constraint(
        "ck_ingestion_jobs_processed_records",
        "ingestion_jobs",
        "processed_records >= 0",
    )
    op.create_check_constraint(
        "ck_ingestion_jobs_retry_count",
        "ingestion_jobs",
        "retry_count >= 0",
    )

    op.add_column(
        "rejected_records",
        sa.Column("source_line", sa.Integer(), nullable=True),
    )
    op.add_column(
        "rejected_records",
        sa.Column("batch_number", sa.Integer(), nullable=True),
    )
    op.create_unique_constraint(
        "uq_rejected_records_job_row",
        "rejected_records",
        ["job_id", "row_number"],
    )
    op.create_check_constraint(
        "ck_rejected_records_batch_positive",
        "rejected_records",
        "batch_number IS NULL OR batch_number >= 1",
    )
    op.create_check_constraint(
        "ck_rejected_records_row_positive",
        "rejected_records",
        "row_number >= 1",
    )
    op.create_check_constraint(
        "ck_rejected_records_source_line_positive",
        "rejected_records",
        "source_line IS NULL OR source_line >= 1",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_rejected_records_source_line_positive",
        "rejected_records",
        type_="check",
    )
    op.drop_constraint(
        "ck_rejected_records_row_positive",
        "rejected_records",
        type_="check",
    )
    op.drop_constraint(
        "ck_rejected_records_batch_positive",
        "rejected_records",
        type_="check",
    )
    op.drop_constraint(
        "uq_rejected_records_job_row",
        "rejected_records",
        type_="unique",
    )
    op.drop_column("rejected_records", "batch_number")
    op.drop_column("rejected_records", "source_line")

    op.drop_constraint(
        "ck_ingestion_jobs_retry_count",
        "ingestion_jobs",
        type_="check",
    )
    op.drop_constraint(
        "ck_ingestion_jobs_processed_records",
        "ingestion_jobs",
        type_="check",
    )
    op.drop_constraint(
        "ck_ingestion_jobs_error_count",
        "ingestion_jobs",
        type_="check",
    )
    op.drop_constraint(
        "ck_ingestion_jobs_current_batch",
        "ingestion_jobs",
        type_="check",
    )
    op.drop_constraint(
        "ck_ingestion_jobs_status",
        "ingestion_jobs",
        type_="check",
    )

    op.execute(
        sa.text(
            """
            UPDATE ingestion_jobs
            SET status = CASE
                WHEN status IN ('queued', 'processing')
                    THEN 'running'
                WHEN status = 'completed_with_errors'
                    THEN 'completed'
                ELSE status
            END
            """
        )
    )

    op.alter_column(
        "ingestion_jobs",
        "status",
        existing_type=sa.String(length=32),
        type_=sa.VARCHAR(length=20),
        existing_nullable=False,
        existing_server_default=sa.text(
            "'received'::character varying"
        ),
    )
    op.create_check_constraint(
        "ck_ingestion_jobs_status",
        "ingestion_jobs",
        (
            "status IN ("
            "'received', "
            "'running', "
            "'completed', "
            "'failed'"
            ")"
        ),
    )

    op.drop_column(
        "ingestion_jobs",
        "rejected_output_location",
    )
    op.drop_column(
        "ingestion_jobs",
        "accepted_output_location",
    )
    op.drop_column("ingestion_jobs", "validation_config")
    op.drop_column("ingestion_jobs", "retry_count")
    op.drop_column("ingestion_jobs", "current_batch")
    op.drop_column("ingestion_jobs", "error_count")
    op.drop_column("ingestion_jobs", "processed_records")

    op.drop_constraint(
        "fk_file_assets_dataset_version_id_dataset_versions",
        "file_assets",
        type_="foreignkey",
    )
    op.drop_index(
        op.f("ix_file_assets_dataset_version_id"),
        table_name="file_assets",
    )
    op.drop_column("file_assets", "parser_version")
    op.drop_column("file_assets", "source_format")
    op.drop_column("file_assets", "dataset_version_id")

    op.drop_column("datasets", "owner")

    op.drop_constraint(
        "ck_accepted_records_source_line_positive",
        "accepted_records",
        type_="check",
    )
    op.drop_constraint(
        "ck_accepted_records_row_positive",
        "accepted_records",
        type_="check",
    )
    op.drop_constraint(
        "ck_accepted_records_batch_positive",
        "accepted_records",
        type_="check",
    )
    op.drop_constraint(
        "uq_accepted_records_job_row",
        "accepted_records",
        type_="unique",
    )
    op.drop_column("accepted_records", "batch_number")
    op.drop_column("accepted_records", "source_line")

    op.drop_index(
        op.f("ix_validation_errors_rejected_record_id"),
        table_name="validation_errors",
    )
    op.drop_index(
        op.f("ix_validation_errors_job_id"),
        table_name="validation_errors",
    )
    op.drop_table("validation_errors")

    op.drop_index(
        op.f("ix_job_checkpoints_job_id"),
        table_name="job_checkpoints",
    )
    op.drop_table("job_checkpoints")

    op.drop_index(
        op.f("ix_audit_events_job_id"),
        table_name="audit_events",
    )
    op.drop_table("audit_events")

    op.drop_index(
        op.f("ix_dataset_versions_dataset_id"),
        table_name="dataset_versions",
    )
    op.drop_index(
        op.f("ix_dataset_versions_checksum_sha256"),
        table_name="dataset_versions",
    )
    op.drop_table("dataset_versions")
