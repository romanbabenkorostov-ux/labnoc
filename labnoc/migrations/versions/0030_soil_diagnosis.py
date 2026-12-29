"""Сопряжённые показатели по срокам обследования участка."""
from alembic import op

revision = "0030_soil_diagnosis"
down_revision = "0029_soil_sites"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE soil_reading(
        site TEXT NOT NULL, sample TEXT NOT NULL, category TEXT NOT NULL,
        indicator TEXT NOT NULL, material TEXT NOT NULL, unit TEXT NOT NULL,
        assay TEXT NOT NULL, value REAL NOT NULL, source TEXT NOT NULL,
        PRIMARY KEY(site,sample,category,indicator,material,unit,assay),
        FOREIGN KEY(site,sample) REFERENCES soil_sample(site,code))""")


def downgrade():
    raise RuntimeError("В базе могут быть сохранены результаты диагностики.")
