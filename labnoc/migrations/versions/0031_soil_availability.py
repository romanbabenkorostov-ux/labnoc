"""Дата получения измерения для проверки прогноза без подглядывания вперёд."""
from alembic import op

revision = "0031_soil_availability"
down_revision = "0030_soil_diagnosis"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE soil_availability(
        site TEXT NOT NULL, sample TEXT NOT NULL, category TEXT NOT NULL,
        indicator TEXT NOT NULL, material TEXT NOT NULL, unit TEXT NOT NULL,
        assay TEXT NOT NULL, available TEXT NOT NULL,
        PRIMARY KEY(site,sample,category,indicator,material,unit,assay),
        FOREIGN KEY(site,sample,category,indicator,material,unit,assay)
        REFERENCES soil_reading(site,sample,category,indicator,material,unit,assay))""")


def downgrade():
    raise RuntimeError("В базе могут быть сохранены даты получения результатов.")
