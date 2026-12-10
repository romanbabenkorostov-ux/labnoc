"""Выводы по конкретной редакции возвращённых результатов."""
from alembic import op

revision = "0009_conclusions"
down_revision = "0008_work_order_profile"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE conclusion (
        id TEXT PRIMARY KEY NOT NULL, receipt TEXT NOT NULL REFERENCES order_return(id),
        ordinal INTEGER NOT NULL, previous TEXT REFERENCES conclusion(id),
        hypothesis TEXT NOT NULL, outcome TEXT NOT NULL, explanation TEXT NOT NULL,
        author TEXT NOT NULL, recorded TEXT NOT NULL, UNIQUE(receipt, ordinal))""")
    for event in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER conclusion_{event} BEFORE {event} ON conclusion
            BEGIN SELECT RAISE(ABORT,'append-only'); END""")


def downgrade():
    raise RuntimeError("Архив сохраняет историю выводов.")
