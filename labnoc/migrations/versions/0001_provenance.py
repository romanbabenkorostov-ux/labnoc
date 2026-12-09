"""Архив и адреса подтверждения ряда ИПБС."""
from alembic import op

revision = "0001_provenance"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE source (
        digest TEXT PRIMARY KEY NOT NULL CHECK(length(digest)=64)
    )""")
    op.execute("""CREATE TABLE revision (
        id TEXT PRIMARY KEY NOT NULL, series TEXT NOT NULL, ordinal INTEGER NOT NULL,
        previous TEXT REFERENCES revision(id), author TEXT NOT NULL, reason TEXT NOT NULL,
        recorded TEXT NOT NULL, book TEXT NOT NULL REFERENCES source(digest),
        report TEXT NOT NULL REFERENCES source(digest), book_name TEXT NOT NULL, report_name TEXT NOT NULL,
        UNIQUE(series,ordinal), UNIQUE(series,book,report)
    )""")
    op.execute("""CREATE TABLE observation (
        revision TEXT NOT NULL REFERENCES revision(id), sheet TEXT NOT NULL, cell TEXT NOT NULL,
        metal TEXT NOT NULL, form TEXT NOT NULL, level TEXT NOT NULL, value REAL NOT NULL,
        block INTEGER NOT NULL, row_num INTEGER NOT NULL, col_num INTEGER NOT NULL,
        component INTEGER NOT NULL CHECK(component IN (1,2)), PRIMARY KEY(revision,sheet,cell)
    )""")
    for table in ("source", "revision", "observation"):
        for event in ("UPDATE", "DELETE"):
            op.execute(f"""CREATE TRIGGER {table}_{event} BEFORE {event} ON {table}
                BEGIN SELECT RAISE(ABORT,'append-only'); END""")


def downgrade():
    raise RuntimeError("Архив зарегистрированных версий допускает только добавление.")