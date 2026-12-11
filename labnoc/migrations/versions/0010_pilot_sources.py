"""Источники справочника КЕК и данные диаграмм ЛабНОЦ для просмотра."""
from alembic import op

revision = "0010_pilot_sources"
down_revision = "0009_conclusions"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE pilot_source(
        id TEXT PRIMARY KEY NOT NULL, kind TEXT NOT NULL, sources TEXT NOT NULL)""")
    op.execute("""CREATE TABLE kek_person(
        source TEXT NOT NULL REFERENCES pilot_source(id), uuid TEXT NOT NULL, name TEXT NOT NULL,
        source_row INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(source,uuid))""")
    op.execute("""CREATE TABLE chart_point_2025(
        source TEXT NOT NULL REFERENCES pilot_source(id), part TEXT NOT NULL, series TEXT NOT NULL,
        point_index INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(source,part,series,point_index))""")


def downgrade():
    raise RuntimeError("Архив сохраняет исходные сведения.")
