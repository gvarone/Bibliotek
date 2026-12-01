"""shelf and diary rating rules

Reglas de calificación que la base garantiza (Alembic no detecta CHECKs nuevos, van a mano):
- La estantería solo tiene nota si el libro está leído o abandonado.
- Una entrada del diario solo tiene nota si la lectura terminó (tiene fecha de fin).

Revision ID: 2b67647aa2ea
Revises: ff81b484f7b2
Create Date: 2026-12-01 01:13:07.015708

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "2b67647aa2ea"
down_revision: str | Sequence[str] | None = "ff81b484f7b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_check_constraint(
        op.f("ck_shelf_entries_rating_requires_read"),
        "shelf_entries",
        "rating IS NULL OR status IN ('READ', 'ABANDONED')",
    )
    op.create_check_constraint(
        op.f("ck_reading_logs_rating_requires_finish"),
        "reading_logs",
        "rating IS NULL OR finished_on IS NOT NULL",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f("ck_reading_logs_rating_requires_finish"), "reading_logs")
    op.drop_constraint(op.f("ck_shelf_entries_rating_requires_read"), "shelf_entries")
