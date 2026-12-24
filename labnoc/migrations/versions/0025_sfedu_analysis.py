"""Гипотезы и зафиксированные выборки конкретной редакции архива."""
from alembic import op

revision = "0025_sfedu_analysis"
down_revision = "0024_sfedu_archive"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE sfedu_analysis(
        id TEXT PRIMARY KEY NOT NULL, archive TEXT NOT NULL REFERENCES sfedu_archive(digest),
        title TEXT NOT NULL, author TEXT NOT NULL, recorded TEXT NOT NULL,
        criteria TEXT NOT NULL, selection TEXT)""")
    for action in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER sfedu_analysis_no_{action.lower()} BEFORE {action}
                       ON sfedu_analysis BEGIN SELECT RAISE(ABORT,'Append a new analysis'); END""")


def downgrade():
    raise RuntimeError("В базе могут быть научные гипотезы и выборки.")
