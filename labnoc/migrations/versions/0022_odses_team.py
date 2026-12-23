"""Поступления файлов и решения по конкурирующим строкам."""
from alembic import op

revision = "0022_odses_team"
down_revision = "0021_odses_comparison"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE odses_delivery(
        id TEXT PRIMARY KEY NOT NULL, received TEXT NOT NULL, filename TEXT NOT NULL,
        digest TEXT NOT NULL, receipt TEXT NOT NULL REFERENCES odses_receipt(digest),
        original BLOB)""")
    op.execute("""CREATE TABLE odses_resolution(
        id TEXT PRIMARY KEY NOT NULL, root TEXT NOT NULL REFERENCES odses_order(id),
        row_key TEXT NOT NULL, candidates TEXT NOT NULL, chosen TEXT NOT NULL,
        author_id TEXT NOT NULL, author TEXT NOT NULL, reason TEXT NOT NULL,
        recorded TEXT NOT NULL, previous TEXT NOT NULL)""")
    for table in ("odses_delivery", "odses_resolution"):
        for action in ("UPDATE", "DELETE"):
            op.execute(f"""CREATE TRIGGER {table}_no_{action.lower()} BEFORE {action} ON {table}
                       BEGIN SELECT RAISE(ABORT,'Append a new version'); END""")


def downgrade():
    raise RuntimeError("В базе могут быть решения по возвратам.")
