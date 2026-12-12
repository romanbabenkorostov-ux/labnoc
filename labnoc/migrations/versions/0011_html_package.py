"""Версии автономных пакетов ODSES и исходные байты HTML."""
from alembic import op

revision = "0011_html_package"
down_revision = "0010_pilot_sources"
branch_labels = None
depends_on = None

def upgrade():
    op.execute("""CREATE TABLE html_package(
        id TEXT PRIMARY KEY NOT NULL, filename TEXT NOT NULL, manifest TEXT NOT NULL, content BLOB NOT NULL)""")

    op.execute("""CREATE TABLE html_table_row(
        package TEXT NOT NULL REFERENCES html_package(id), table_no INTEGER NOT NULL,
        row_no INTEGER NOT NULL, cells TEXT NOT NULL, PRIMARY KEY(package,table_no,row_no))""")


def downgrade():
    raise RuntimeError("Архив сохраняет исходные сведения.")
