"""Версии дизайна с назначениями и их документальными основаниями."""
from alembic import op

revision = "0002_design"
down_revision = "0001_provenance"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE design_revision (
        id TEXT PRIMARY KEY NOT NULL,
        experiment TEXT NOT NULL,
        ordinal INTEGER NOT NULL CHECK(ordinal > 0),
        previous TEXT REFERENCES design_revision(id),
        recorded TEXT NOT NULL,
        snapshot TEXT NOT NULL,
        UNIQUE(experiment, ordinal)
    )""")
    for event in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER design_revision_{event} BEFORE {event} ON design_revision
            BEGIN SELECT RAISE(ABORT,'append-only'); END""")


def downgrade():
    raise RuntimeError("В архиве сохраняются все версии дизайна.")
