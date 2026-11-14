"""add ingestion submissions and file results

Revision ID: 028cdb34c435
Revises: 67d7a81ccec8
Create Date: 2026-11-14 00:43:21.592371

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '028cdb34c435'
down_revision: Union[str, None] = '67d7a81ccec8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    op.create_table(
        "ingestion_submissions",
        sa.Column("id", sa.UUID(as_uuid=False), primary_key=True),
        sa.Column("submitted_by", sa.String(255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    op.create_table(
        "ingestion_submission_files",
        sa.Column("id", sa.UUID(as_uuid=False), primary_key=True),
        sa.Column(
            "submission_id",
            sa.UUID(as_uuid=False),
            sa.ForeignKey("ingestion_submissions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=True),
        sa.Column("drive_file_id", sa.String(255), nullable=True),
        sa.Column(
            "intake_status",
            sa.String(32),
            server_default="pending",
            nullable=False,
        ),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column(
            "file_asset_id",
            sa.Integer(),
            sa.ForeignKey("file_assets.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "ingestion_job_id",
            sa.UUID(as_uuid=False),
            sa.ForeignKey("ingestion_jobs.job_id", ondelete="SET NULL"),
            nullable=True,
        ),
                sa.Column(
            "schema_configuration_version_id",
            sa.UUID(as_uuid=False),
            sa.ForeignKey(
                "schema_configuration_versions.id",
                name="fk_submission_files_schema_version",
                ondelete="RESTRICT",
            ),
            nullable=True,
        ),
        sa.Column(
            "target_profile_version_id",
            sa.UUID(as_uuid=False),
            sa.ForeignKey(
                "target_profile_versions.id",
                name="fk_submission_files_target_version",
                ondelete="RESTRICT",
            ),
            nullable=True,
        ),
        sa.CheckConstraint(
            "source IN ('local', 'google_drive')",
            name="ck_ingestion_submission_files_source",
        ),
    )

    op.create_index(
        "ix_ingestion_submission_files_submission_id",
        "ingestion_submission_files",
        ["submission_id"],
    )


def downgrade():
    op.drop_table("ingestion_submission_files")
    op.drop_table("ingestion_submissions")