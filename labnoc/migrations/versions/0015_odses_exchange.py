"""Задания и исходные возвраты четырёхлистового обмена ODSES 4.1."""
from alembic import op

revision = "0015_odses_exchange"
down_revision = "0014_odses"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE odses_order(
        id TEXT PRIMARY KEY NOT NULL, search_id TEXT NOT NULL REFERENCES observation_search(id),
        issued TEXT NOT NULL, plan TEXT NOT NULL, workbook BLOB NOT NULL)""")
    op.execute("""CREATE TABLE odses_receipt(
        digest TEXT PRIMARY KEY NOT NULL, order_id TEXT NOT NULL REFERENCES odses_order(id),
        received TEXT NOT NULL, filename TEXT NOT NULL, workbook BLOB NOT NULL,
        actual TEXT NOT NULL, results TEXT NOT NULL)""")


def downgrade():
    raise RuntimeError("Архив содержит выданные задания и исходные книги.")
