"""Неизменяемые результаты группового анализа при сохранённой выборке."""
from alembic import op

revision = "0026_sfedu_groups"
down_revision = "0025_sfedu_analysis"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE sfedu_groups(
        sample TEXT PRIMARY KEY NOT NULL REFERENCES sfedu_analysis(id),
        method TEXT NOT NULL, results TEXT NOT NULL)""")
    for action in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER sfedu_groups_no_{action.lower()} BEFORE {action}
                       ON sfedu_groups BEGIN SELECT RAISE(ABORT,'Append a new report'); END""")


def downgrade():
    raise RuntimeError("В базе могут быть результаты группового анализа.")
