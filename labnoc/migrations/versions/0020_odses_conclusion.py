"""Вывод исследователя по принятой книге ODSES 4.1."""
from alembic import op

revision = "0020_odses_conclusion"
down_revision = "0019_question_replies"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE odses_conclusion(
        receipt TEXT NOT NULL REFERENCES odses_receipt(digest),
        version INTEGER NOT NULL CHECK(version > 0),
        outcome TEXT NOT NULL CHECK(outcome IN ('подтверждена','не подтверждена',
            'недостаточно данных','поисковый опыт')),
        explanation TEXT NOT NULL CHECK(length(trim(explanation)) > 0),
        author TEXT NOT NULL CHECK(length(trim(author)) > 0),
        recorded TEXT NOT NULL,
        PRIMARY KEY(receipt,version))""")
    for action in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER conclusion_odses_no_{action.lower()} BEFORE {action} ON odses_conclusion
                       BEGIN SELECT RAISE(ABORT,'Append a new conclusion version'); END""")


def downgrade():
    raise RuntimeError("В базе могут быть выводы исследователей.")
