"""Исходный бланк CCA и заполненная ведомость хранятся без перезаписи."""
from alembic import op

revision = "0026_cca_sheet"
down_revision = "0025_sfedu_analysis"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE cca_sheet (
        ticket TEXT PRIMARY KEY NOT NULL, project TEXT NOT NULL, trial TEXT NOT NULL,
        original BLOB NOT NULL, original_sha256 TEXT NOT NULL,
        returned BLOB NOT NULL, file_sha256 TEXT NOT NULL,
        row_count INTEGER NOT NULL CHECK(row_count>0),
        recorded TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    op.execute("""CREATE TABLE cca_claim (
        ticket TEXT NOT NULL REFERENCES cca_sheet(ticket), observation TEXT NOT NULL,
        payload TEXT NOT NULL, PRIMARY KEY(ticket, observation))""")
    for table in ("cca_sheet","cca_claim"):
        for action in ("UPDATE","DELETE"):
            op.execute(f"""CREATE TRIGGER {table}_no_{action.lower()} BEFORE {action} ON {table}
                           BEGIN SELECT RAISE(ABORT,'New CCA ticket required'); END""")


def downgrade():
    raise RuntimeError("Откат удалил бы историю ведомостей CCA.")
