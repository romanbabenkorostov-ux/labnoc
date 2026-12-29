"""Паспорта участков и история проб по точкам отбора."""
from alembic import op

revision = "0029_soil_sites"
down_revision = "0028_sfedu_models"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE soil_site(
        id TEXT PRIMARY KEY NOT NULL, name TEXT NOT NULL,
        soil TEXT NOT NULL, purpose TEXT NOT NULL)""")
    op.execute("""CREATE TABLE soil_point(
        site TEXT NOT NULL REFERENCES soil_site(id), code TEXT NOT NULL,
        location TEXT NOT NULL, PRIMARY KEY(site, code))""")
    op.execute("""CREATE TABLE soil_sample(
        site TEXT NOT NULL, code TEXT NOT NULL, point TEXT NOT NULL,
        top_cm REAL NOT NULL CHECK(top_cm >= 0),
        bottom_cm REAL NOT NULL CHECK(bottom_cm > top_cm),
        sampled TEXT NOT NULL, method TEXT NOT NULL, collector TEXT NOT NULL,
        previous TEXT, FOREIGN KEY(site, previous) REFERENCES soil_sample(site, code),
        PRIMARY KEY(site, code), FOREIGN KEY(site, point) REFERENCES soil_point(site, code))""")


def downgrade():
    raise RuntimeError("В базе могут быть сохранены паспорта участков.")
