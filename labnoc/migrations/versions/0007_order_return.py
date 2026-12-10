"""Редакции возвратов и адреса строк результатов."""
from alembic import op

revision = "0007_order_return"
down_revision = "0006_work_order"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE order_return (
        id TEXT PRIMARY KEY NOT NULL, order_id TEXT NOT NULL REFERENCES work_order(id),
        ordinal INTEGER NOT NULL, previous TEXT REFERENCES order_return(id),
        recorded TEXT NOT NULL, filename TEXT NOT NULL, digest TEXT NOT NULL,
        UNIQUE(order_id,ordinal), UNIQUE(order_id,digest)
    )""")
    op.execute("""CREATE TABLE returned_row (
        receipt TEXT NOT NULL REFERENCES order_return(id), row_key TEXT NOT NULL,
        row_number INTEGER NOT NULL, value_json TEXT NOT NULL, comment TEXT,
        PRIMARY KEY(receipt,row_key), UNIQUE(receipt,row_number)
    )""")
    for table in ("order_return", "returned_row"):
        for event in ("UPDATE", "DELETE"):
            op.execute(f"""CREATE TRIGGER {table}_{event} BEFORE {event} ON {table}
                BEGIN SELECT RAISE(ABORT,'append-only'); END""")


def downgrade():
    raise RuntimeError("Архив сохраняет предыдущие возвраты.")
