"""Экспертные решения по строкам принятых книг ODSES."""
from alembic import op

revision = "0016_odses_review"
down_revision = "0015_odses_exchange"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE odses_result_review(
        receipt TEXT NOT NULL REFERENCES odses_receipt(digest),
        row_key TEXT NOT NULL,
        version INTEGER NOT NULL CHECK(version > 0),
        status TEXT NOT NULL CHECK(status IN ('valid','suspect','invalid','not_measured')),
        check_outcome TEXT NOT NULL CHECK(check_outcome IN ('expert_confirmed','rejected')),
        status_by TEXT NOT NULL CHECK(status_by='expert:LabnocExperts'),
        reason TEXT NOT NULL CHECK(length(trim(reason)) > 0),
        recorded TEXT NOT NULL,
        PRIMARY KEY(receipt,row_key,version))""")
    for action in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER review_no_{action.lower()} BEFORE {action} ON odses_result_review
                       BEGIN SELECT RAISE(ABORT,'Append a new review version'); END""")


def downgrade():
    raise RuntimeError("В архиве могут быть решения экспертов.")
