"""merge target database and local authentication

Revision ID: 099e12a4b759
Revises: ad25a1009c54, 5db6df16e3fe
Create Date: 2026-10-28 14:43:53.071803

"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "099e12a4b759"
down_revision: str | None = ("ad25a1009c54", "5db6df16e3fe")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
