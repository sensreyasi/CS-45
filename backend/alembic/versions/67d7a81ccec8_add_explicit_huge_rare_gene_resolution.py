"""add explicit HuGE rare gene resolution

Revision ID: 67d7a81ccec8
Revises: 82dce4237779
Create Date: 2026-10-29 17:36:13.111369

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "67d7a81ccec8"
down_revision: str | None = "82dce4237779"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    connection = op.get_bind()
    existing = connection.execute(
        sa.text("SELECT EXISTS (SELECT 1 FROM scientific_huge_rare_links)")
    ).scalar_one()
    if existing:
        raise RuntimeError(
            "Existing HuGE rare links require explicit mapping-evidence "
            "reconciliation before this migration can run."
        )

    op.add_column(
        "scientific_huge_rare_links",
        sa.Column("gene_mapping_link_id", sa.UUID(as_uuid=False), nullable=True),
    )
    op.add_column(
        "scientific_huge_rare_links",
        sa.Column("resolution_method", sa.Text(), nullable=False),
    )
    op.add_column(
        "scientific_huge_rare_links",
        sa.Column("resolution_note", sa.Text(), nullable=True),
    )
    op.alter_column(
        "scientific_huge_rare_links",
        "gene_id",
        existing_type=sa.UUID(),
        nullable=True,
    )
    op.create_index(
        "ix_sci_huge_rare_mapping",
        "scientific_huge_rare_links",
        ["gene_mapping_link_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_sci_huge_rare_mapping",
        "scientific_huge_rare_links",
        "scientific_gene_mapping_links",
        ["gene_mapping_link_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_sci_huge_rare_resolution",
        "scientific_huge_rare_links",
        "(resolution_method = 'gene_mapping' "
        "AND gene_id IS NOT NULL AND gene_mapping_link_id IS NOT NULL) "
        "OR (resolution_method = 'unresolved' "
        "AND gene_id IS NULL AND gene_mapping_link_id IS NULL)",
    )
    # ### end Alembic commands ###


def downgrade() -> None:
    connection = op.get_bind()
    unresolved = connection.execute(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM scientific_huge_rare_links "
            "WHERE gene_id IS NULL)"
        )
    ).scalar_one()
    if unresolved:
        raise RuntimeError(
            "Cannot downgrade while unresolved HuGE rare links exist; "
            "the previous schema requires a gene for every link."
        )

    op.drop_constraint(
        "ck_sci_huge_rare_resolution",
        "scientific_huge_rare_links",
        type_="check",
    )
    op.drop_constraint(
        "fk_sci_huge_rare_mapping",
        "scientific_huge_rare_links",
        type_="foreignkey",
    )
    op.drop_index(
        "ix_sci_huge_rare_mapping",
        table_name="scientific_huge_rare_links",
    )
    op.alter_column(
        "scientific_huge_rare_links",
        "gene_id",
        existing_type=sa.UUID(),
        nullable=False,
    )
    op.drop_column("scientific_huge_rare_links", "resolution_note")
    op.drop_column("scientific_huge_rare_links", "resolution_method")
    op.drop_column("scientific_huge_rare_links", "gene_mapping_link_id")
    # ### end Alembic commands ###
