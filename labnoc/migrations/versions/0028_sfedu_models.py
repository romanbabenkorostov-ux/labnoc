"""Версии паспортов проверенных моделей ЮФУ."""
from alembic import op

revision = "0028_sfedu_models"
down_revision = "0027_sfedu_cca"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE sfedu_models(
        id TEXT PRIMARY KEY NOT NULL,
        sample TEXT NOT NULL REFERENCES sfedu_analysis(id),
        previous TEXT REFERENCES sfedu_models(id),
        author TEXT NOT NULL, recorded TEXT NOT NULL, passport TEXT NOT NULL)""")
    for action in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER sfedu_models_no_{action.lower()} BEFORE {action}
                       ON sfedu_models BEGIN SELECT RAISE(ABORT,'Append a new model'); END""")


def downgrade():
    raise RuntimeError("В базе могут быть сохранённые версии моделей.")
