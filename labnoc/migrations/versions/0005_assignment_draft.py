"""Связь черновика задания с сохранённым поиском."""
from alembic import op

revision = "0005_assignment_draft"
down_revision = "0004_search"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE assignment_draft (
        id TEXT PRIMARY KEY NOT NULL,
        search_id TEXT NOT NULL UNIQUE REFERENCES observation_search(id),
        created TEXT NOT NULL
    )""")


def downgrade():
    raise RuntimeError("Архив сохраняет черновики заданий.")
