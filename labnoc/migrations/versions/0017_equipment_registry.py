"""Общий реестр приборов и подтверждённые назначения на дату опыта."""
from alembic import op

revision = "0017_equipment_registry"
down_revision = "0016_odses_review"
branch_labels = None
depends_on = None

SCHEMA = """
CREATE TABLE organization(
    id TEXT PRIMARY KEY NOT NULL, name TEXT NOT NULL, normalized TEXT NOT NULL UNIQUE);
CREATE TABLE equipment_source(
    digest TEXT PRIMARY KEY NOT NULL, filename TEXT NOT NULL, sheet TEXT NOT NULL);
CREATE TABLE equipment_unit(
    id TEXT PRIMARY KEY NOT NULL, inventory_no TEXT NOT NULL, name TEXT NOT NULL,
    listed_org TEXT NOT NULL REFERENCES organization(id), accounted_on TEXT,
    source_digest TEXT REFERENCES equipment_source(digest), source_row INTEGER,
    UNIQUE(listed_org,inventory_no), UNIQUE(source_digest,source_row));
CREATE TABLE equipment_set(
    id TEXT PRIMARY KEY NOT NULL, experiment_uuid TEXT NOT NULL, revision TEXT NOT NULL,
    title TEXT NOT NULL, used_on TEXT NOT NULL, recorded TEXT NOT NULL);
CREATE INDEX ix_equipment_set ON equipment_set(experiment_uuid,revision,recorded);
CREATE TABLE equipment_affiliation(
    id TEXT PRIMARY KEY NOT NULL, unit_id TEXT NOT NULL REFERENCES equipment_unit(id),
    organization_id TEXT NOT NULL REFERENCES organization(id),
    used_from TEXT NOT NULL, used_to TEXT NOT NULL CHECK(used_to>=used_from),
    confirmation_basis TEXT NOT NULL CHECK(length(trim(confirmation_basis))>0));
CREATE INDEX ix_equipment_dates ON equipment_affiliation(unit_id,used_from,used_to);
CREATE TABLE equipment_use(
    set_id TEXT NOT NULL REFERENCES equipment_set(id),
    affiliation_id TEXT NOT NULL REFERENCES equipment_affiliation(id),
    purpose TEXT, method_id TEXT, settings TEXT, operator_id TEXT,
    PRIMARY KEY(set_id,affiliation_id));
CREATE TABLE equipment_question(
    id TEXT PRIMARY KEY NOT NULL, affiliation_id TEXT NOT NULL REFERENCES equipment_affiliation(id),
    question TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', answer TEXT);
CREATE VIEW odses_equipment_use AS
    SELECT i.batch,i.experiment_id,s.id AS set_id,a.unit_id,a.organization_id,a.used_from,a.used_to,
           a.confirmation_basis,u.purpose,u.method_id,u.settings,u.operator_id
    FROM odses_identity i JOIN equipment_set s ON s.experiment_uuid=i.uuid AND s.revision=i.batch
    JOIN equipment_use u ON u.set_id=s.id JOIN equipment_affiliation a ON a.id=u.affiliation_id;
"""


def upgrade():
    for statement in SCHEMA.strip().split(";"):
        if statement.strip():
            op.get_bind().exec_driver_sql(statement.strip())


def downgrade():
    raise RuntimeError("В реестре могут быть подтверждённые назначения приборов.")
