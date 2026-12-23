"""Выбранное основание сравнения для конкретной версии вывода."""
from alembic import op

revision = "0021_odses_comparison"
down_revision = "0020_odses_conclusion"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE odses_comparison(
        receipt TEXT NOT NULL, version INTEGER NOT NULL, recorded TEXT NOT NULL,
        baseline TEXT NOT NULL, subject TEXT NOT NULL CHECK(subject <> baseline),
        statement TEXT NOT NULL,
        PRIMARY KEY(receipt,version,recorded),
        FOREIGN KEY(receipt,version) REFERENCES odses_conclusion(receipt,version))""")
    for action in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER comparison_no_{action.lower()} BEFORE {action} ON odses_comparison
                       BEGIN SELECT RAISE(ABORT,'Append a new conclusion version'); END""")


def downgrade():
    raise RuntimeError("В базе могут быть сравнения по принятым книгам.")
