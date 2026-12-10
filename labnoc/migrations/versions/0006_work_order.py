"""Выпуск задания по черновику и версии дизайна."""
from alembic import op

revision = "0006_work_order"
down_revision = "0005_assignment_draft"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE work_order (
        id TEXT PRIMARY KEY NOT NULL, draft TEXT NOT NULL REFERENCES assignment_draft(id),
        design TEXT NOT NULL REFERENCES design_revision(id), issued TEXT NOT NULL,
        UNIQUE(draft,design)
    )""")


def downgrade():
    raise RuntimeError("Архив сохраняет выданные задания.")
