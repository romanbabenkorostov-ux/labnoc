"""Идентичность опыта при нескольких редакциях карточки."""
from alembic import op

revision = "0012_experiment_identity"
down_revision = "0011_html_package"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE TABLE experiment_identity(alias TEXT PRIMARY KEY NOT NULL, uuid TEXT UNIQUE NOT NULL)")
    from labnoc.experiment_identity import synchronize
    synchronize(op.get_bind().connection.driver_connection)


def downgrade():
    raise RuntimeError("Архив сохраняет идентификаторы опытов.")
