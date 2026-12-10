"""Два входных наблюдения одной редакции для коэффициента таблицы 1.5.2."""
from alembic import op

revision = "0003_reduction_ratio"
down_revision = "0002_design"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE reduction_ratio (
        revision TEXT NOT NULL, sheet TEXT NOT NULL, micro_cell TEXT NOT NULL, nano_cell TEXT NOT NULL,
        calculated REAL NOT NULL, reported REAL NOT NULL, block INTEGER NOT NULL,
        row_num INTEGER NOT NULL, col_num INTEGER NOT NULL,
        PRIMARY KEY(revision,sheet,micro_cell), UNIQUE(revision,sheet,nano_cell),
        UNIQUE(revision,block,row_num,col_num), CHECK(micro_cell <> nano_cell),
        FOREIGN KEY(revision,sheet,micro_cell) REFERENCES observation(revision,sheet,cell),
        FOREIGN KEY(revision,sheet,nano_cell) REFERENCES observation(revision,sheet,cell)
    )""")
    for event in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER reduction_ratio_{event} BEFORE {event} ON reduction_ratio
            BEGIN SELECT RAISE(ABORT,'append-only'); END""")


def downgrade():
    raise RuntimeError("В архиве сохраняются все версии коэффициентов.")
