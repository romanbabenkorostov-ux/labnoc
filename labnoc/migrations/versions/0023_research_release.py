"""Неизменяемые выпуски исследования для внутреннего обмена."""
from alembic import op

revision = "0023_research_release"
down_revision = "0022_odses_team"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE research_release(
        id TEXT PRIMARY KEY NOT NULL, previous TEXT, recorded TEXT NOT NULL,
        title TEXT NOT NULL, author TEXT NOT NULL, digest TEXT NOT NULL, html BLOB NOT NULL)""")
    for action in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER research_release_no_{action.lower()} BEFORE {action}
                   ON research_release BEGIN SELECT RAISE(ABORT,'Append a new release'); END""")


def downgrade():
    raise RuntimeError("В базе могут быть выпуски исследований.")
