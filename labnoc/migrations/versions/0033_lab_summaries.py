"""Сводки лаборатории отдельно от результатов по делянкам."""
from alembic import op

revision = "0033_lab_summaries"
down_revision = "0032_soil_monitoring"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE odses_summary(
        id TEXT PRIMARY KEY NOT NULL, order_id TEXT NOT NULL REFERENCES odses_order(id),
        received TEXT NOT NULL, filename TEXT NOT NULL, workbook BLOB NOT NULL,
        digest TEXT NOT NULL, observations TEXT NOT NULL)""")


def downgrade():
    raise RuntimeError("В базе могут быть сводки лаборатории.")
