"""Формат выданной книги для проверки обязательного листа ODSES."""
from alembic import op

revision = "0008_work_order_profile"
down_revision = "0007_order_return"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE work_order ADD COLUMN profile_version INTEGER NOT NULL DEFAULT 0 CHECK(profile_version IN (0,1))")


def downgrade():
    raise RuntimeError("Архив сохраняет форматы ранее выданных заданий.")
