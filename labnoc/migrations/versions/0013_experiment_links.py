"""Представления для связи опытов с редакциями и рисунками парного KMZ."""
from alembic import op

revision = "0013_experiment_links"
down_revision = "0012_experiment_identity"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE VIEW experiment_revision AS SELECT e.uuid AS experiment_uuid,h.id AS revision,"
               "h.filename AS source_name FROM html_package h JOIN experiment_identity e ON e.alias=h.filename")
    from labnoc.experiment_identity import ensure
    db=op.get_bind().connection.driver_connection
    for (name,) in db.execute("SELECT DISTINCT experiment FROM design_revision").fetchall():
        ensure(db, "design:"+name)


def downgrade():
    raise RuntimeError("Архив сохраняет связи редакций.")
