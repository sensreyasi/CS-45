"""add per user google oauth connections

Revision ID: 259020a13b54
Revises: 028cdb34c435
Create Date: 2026-11-15 18:21:21.730955
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "259020a13b54"
down_revision: str | None = "028cdb34c435"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "google_oauth_connections",
        sa.Column(
            "id",
            sa.Integer(),
            primary_key=True,
        ),
        sa.Column(
            "user_account_id",
            sa.Integer(),
            sa.ForeignKey(
                "user_accounts.id",
                ondelete="CASCADE",
            ),
            nullable=False,
        ),
        sa.Column(
            "google_subject",
            sa.String(length=255),
            nullable=True,
        ),
        sa.Column(
            "encrypted_refresh_token",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "scopes",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "user_account_id",
            name="uq_google_oauth_connection_user",
        ),
    )

    op.create_index(
        "ix_google_oauth_connections_user_account_id",
        "google_oauth_connections",
        ["user_account_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_google_oauth_connections_user_account_id",
        table_name="google_oauth_connections",
    )

    op.drop_table("google_oauth_connections")
