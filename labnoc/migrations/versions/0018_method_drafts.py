"""Карточки почвоведов до согласования пакета ODSES."""
from alembic import op

revision = "0018_method_drafts"
down_revision = "0017_equipment_registry"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    conn.exec_driver_sql("""CREATE TABLE method_draft(
        id TEXT PRIMARY KEY NOT NULL, title TEXT NOT NULL, indicator TEXT NOT NULL,
        unit TEXT NOT NULL, document TEXT NOT NULL, description TEXT NOT NULL,
        equipment_class TEXT NOT NULL, method_key TEXT NOT NULL, edition TEXT NOT NULL,
        details TEXT NOT NULL, question TEXT NOT NULL)""")
    conn.exec_driver_sql("""CREATE TABLE method_origin(
        draft TEXT NOT NULL REFERENCES method_draft(id), digest TEXT NOT NULL,
        filename TEXT NOT NULL, address TEXT NOT NULL,
        PRIMARY KEY(draft,digest,filename,address))""")
    conn.exec_driver_sql("""CREATE TABLE method_question(
        draft TEXT NOT NULL REFERENCES method_draft(id), question TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'open', answer TEXT, PRIMARY KEY(draft,question))""")


def downgrade():
    raise RuntimeError("В базе могут быть заполненные карточки методик.")
