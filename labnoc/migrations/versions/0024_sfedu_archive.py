"""Редакции архивов ЮФУ и история согласования."""
from alembic import op

revision = "0024_sfedu_archive"
down_revision = "0023_research_release"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE sfedu_archive(
        digest TEXT PRIMARY KEY NOT NULL, name TEXT NOT NULL, content BLOB NOT NULL)""")
    op.execute("""CREATE TABLE sfedu_review(
        id TEXT PRIMARY KEY NOT NULL, archive TEXT NOT NULL REFERENCES sfedu_archive(digest),
        subject TEXT NOT NULL, previous TEXT, recorded TEXT NOT NULL,
        author TEXT NOT NULL, decision TEXT NOT NULL, reason TEXT NOT NULL)""")
    for table in ("sfedu_archive", "sfedu_review"):
        for action in ("UPDATE", "DELETE"):
            op.execute(f"""CREATE TRIGGER {table}_no_{action.lower()} BEFORE {action}
                       ON {table} BEGIN SELECT RAISE(ABORT,'Append a new version'); END""")


def downgrade():
    raise RuntimeError("В базе могут быть архивы и решения авторов.")
