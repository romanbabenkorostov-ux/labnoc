"""Сохранённые запросы к архиву наблюдений ИПБС."""
from alembic import op

revision = "0004_search"
down_revision = "0003_reduction_ratio"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE observation_search (
        id TEXT PRIMARY KEY NOT NULL, recorded TEXT NOT NULL,
        revision TEXT REFERENCES revision(id), criteria TEXT NOT NULL, matches TEXT NOT NULL
    )""")
    for event in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER observation_search_{event} BEFORE {event} ON observation_search
            BEGIN SELECT RAISE(ABORT,'append-only'); END""")


def downgrade():
    raise RuntimeError("Архив сохраняет историю поисковых запросов.")
