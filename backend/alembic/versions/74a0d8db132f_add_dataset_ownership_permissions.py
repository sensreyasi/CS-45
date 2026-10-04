"""Add dataset ownership and explicit read permissions.

Revision ID: 74a0d8db132f
Revises: a1352cd1a644
Create Date: 2026-09-27 01:45:20.775164
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# Revision identifiers used by Alembic.
revision: str = "74a0d8db132f"
down_revision: str | None = "a1352cd1a644"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LEGACY_DATASET_OWNER_SUB = "legacy-system-owner"


def upgrade() -> None:
    """Add durable dataset ownership and explicit READ grants."""

    # Existing Week 6 datasets may have no owner. Backfill them before
    # enforcing the Week 8 non-null ownership invariant.
    op.execute(
        sa.text(
            "UPDATE datasets "
            "SET owner = :legacy_owner "
            "WHERE owner IS NULL OR btrim(owner) = ''"
        ).bindparams(
            legacy_owner=LEGACY_DATASET_OWNER_SUB
        )
    )

    op.alter_column(
        "datasets",
        "owner",
        existing_type=sa.VARCHAR(length=255),
        nullable=False,
    )

    op.create_index(
        op.f("ix_datasets_owner"),
        "datasets",
        ["owner"],
        unique=False,
    )

    op.create_table(
        "dataset_permissions",
        sa.Column(
            "id",
            sa.Integer(),
            nullable=False,
        ),
        sa.Column(
            "dataset_id",
            sa.Integer(),
            nullable=False,
        ),
        sa.Column(
            "subject",
            sa.String(length=255),
            nullable=False,
        ),
        sa.Column(
            "permission",
            sa.String(length=16),
            server_default="READ",
            nullable=False,
        ),
        sa.Column(
            "granted_by",
            sa.String(length=255),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "permission IN ('READ')",
            name="ck_dataset_permissions_permission",
        ),
        sa.ForeignKeyConstraint(
            ["dataset_id"],
            ["datasets.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "dataset_id",
            "subject",
            "permission",
            name=(
                "uq_dataset_permissions_"
                "dataset_subject_permission"
            ),
        ),
    )

    op.create_index(
        op.f("ix_dataset_permissions_dataset_id"),
        "dataset_permissions",
        ["dataset_id"],
        unique=False,
    )

    op.create_index(
        op.f("ix_dataset_permissions_subject"),
        "dataset_permissions",
        ["subject"],
        unique=False,
    )


def downgrade() -> None:
    """Remove explicit permissions and relax dataset ownership."""

    op.drop_index(
        op.f("ix_dataset_permissions_subject"),
        table_name="dataset_permissions",
    )

    op.drop_index(
        op.f("ix_dataset_permissions_dataset_id"),
        table_name="dataset_permissions",
    )

    op.drop_table("dataset_permissions")

    op.drop_index(
        op.f("ix_datasets_owner"),
        table_name="datasets",
    )

    op.alter_column(
        "datasets",
        "owner",
        existing_type=sa.VARCHAR(length=255),
        nullable=True,
    )
