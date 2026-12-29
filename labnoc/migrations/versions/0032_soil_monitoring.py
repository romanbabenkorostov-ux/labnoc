"""Связь зафиксированного сценария с участком и журналом обработки."""
from alembic import op

revision = "0032_soil_monitoring"
down_revision = "0031_soil_availability"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE soil_scenario(
        analysis TEXT PRIMARY KEY NOT NULL REFERENCES sfedu_analysis(id),
        site TEXT NOT NULL, sample TEXT NOT NULL,
        FOREIGN KEY(site,sample) REFERENCES soil_sample(site,code),
        UNIQUE(analysis,site))""")
    op.execute("""CREATE TABLE soil_treatment(
        analysis TEXT PRIMARY KEY NOT NULL, site TEXT NOT NULL, variant TEXT NOT NULL,
        reference TEXT NOT NULL, applied TEXT NOT NULL, target TEXT NOT NULL,
        dose TEXT NOT NULL, technique TEXT NOT NULL, operator TEXT NOT NULL,
        FOREIGN KEY(analysis,site) REFERENCES soil_scenario(analysis,site),
        FOREIGN KEY(site,reference) REFERENCES soil_sample(site,code),
        CHECK(target>applied))""")


def downgrade():
    raise RuntimeError("В базе могут быть записи об обработке участков.")
