"""Загрузка редакции ODSES 4.1 в мигрированную рабочую пару."""
import argparse
from contextlib import closing
from datetime import date
import json
import math
from pathlib import Path

from . import workspace_pair as pair
from .experiment_identity import catalog, is_uuid7

PILOT_DIGEST = "1b7668f690adbdae5255c2d27756d9eda23c09a6b89228209b2c8420291d10b2"
TABLES = """schema_info experiment_role participant ontology scale scale_step ontology_term
method term_value data_file experiment experiment_participant analysis_catalog analysis_performer
factor factor_level factor_relation design_cell design_cell_level plot experiment_condition
environment_profile observation derived_result derived_result_source hypothesis_group hypothesis
predicate_node hypothesis_outcome review_question""".split()

# Коды сопоставлены с двумя комплектами ведомости ЛабНОЦ 2025 по листу и дизайну.
ARCHIVE = {"2025.big": "case-element-large25.html", "2025.small": "case-element-small25.html"}


def insert_rows(db, batch, table, rows):
    name = "odses_" + table
    columns = {r[1]: r[2] for r in db.execute(f"PRAGMA table_info({name})") if r[1] != "batch"}
    for row in rows:
        if table == "method_set_item":
            flag = row.get("required", 0)
            if type(flag) not in (int, bool) or flag not in (0, 1):
                raise ValueError("Для required укажите 0 или 1")
            row = dict(row, required=int(flag))
        for key, value in row.items():
            kind = columns.get(key)
            if not kind or (value is not None and not (
                (kind == "TEXT" and isinstance(value, str))
                or (kind == "INTEGER" and type(value) is int)
                or (kind == "REAL" and type(value) in (float, int) and math.isfinite(value))
            )):
                raise ValueError(f"Недопустимое поле или тип {table}.{key}")
        fields = ", ".join(map(pair.ident, row))
        marks = ", ".join("?" for _ in row)
        db.execute(f"INSERT INTO {name}(batch, {fields}) VALUES (?, {marks})",
                   (batch, *row.values()))


def load(db, raw, files):
    batch = pair.digest(raw)
    if db.execute("SELECT 1 FROM odses_package WHERE digest=?", (batch,)).fetchone():
        for key, expected in db.execute("SELECT id, checksum_sha256 FROM odses_data_file WHERE batch=?", (batch,)):
            path = files[key]
            if pair.filehash(path) != expected:
                raise ValueError(f"Контрольная сумма отличается от зарегистрированной для {path.name}")
        return 0
    data = json.loads(raw)
    seed = data["seed"]
    extra = {"method_set", "method_set_item"}
    if data["meta"]["odses_version_base"] != "4.1" or set(seed) - extra != set(TABLES):
        raise ValueError("Ожидается комплект таблиц ODSES 4.1")
    generated = date.fromisoformat(data["meta"]["generated"])
    db.execute("INSERT INTO odses_package VALUES (?,?,?)", (batch, generated.isoformat(), raw))
    for item in seed["data_file"]:
        path = files[item["id"]]
        checksum = pair.filehash(path)
        if item.get("checksum_sha256") not in (None, checksum):
            raise ValueError(f"Контрольная сумма отличается для {path.name}")
        item["checksum_sha256"] = checksum
    identities = []
    for item in seed["experiment"]:
        key = item["id"]
        if not is_uuid7(key):
            raise ValueError(f"Неверный UUID опыта {key}")
        alias = ARCHIVE.get(item["code"])
        uid = catalog()[alias]["uuid"] if alias else key
        identities.append((batch, key, uid))
    for participant in seed["participant"]:
        if not is_uuid7(participant["id"]):
            raise ValueError("Неверный UUID участника")
    for table in TABLES:
        if table == "experiment":
            for optional in ("method_set", "method_set_item"):
                insert_rows(db, batch, optional, seed.get(optional, []))
        insert_rows(db, batch, table, seed[table])
    db.executemany("INSERT INTO odses_identity VALUES (?,?,?)", identities)
    if batch == PILOT_DIGEST:
        db.execute("""UPDATE odses_review_question SET status='answered', answer=?
                      WHERE batch=? AND id='rq:1'""",
                   ("Владелец подтвердил независимые повторности верхних матриц обоих опытов 2025 года. "
                    "Основание — spec/measurement-replication.md.", batch))
    mismatch = db.execute("""
        SELECT l.design_cell_id FROM odses_design_cell_level l
        JOIN odses_design_cell c ON c.batch=l.batch AND c.id=l.design_cell_id
        JOIN odses_factor f ON f.batch=l.batch AND f.id=l.factor_id
        JOIN odses_factor_level v ON v.batch=l.batch AND v.id=l.level_id
        WHERE l.batch=? AND (f.experiment_id<>c.experiment_id OR v.factor_id<>f.id)
    """, (batch,)).fetchone()
    if mismatch:
        raise ValueError(f"Чужой фактор или уровень в ячейке {mismatch[0]}")
    return sum(len(rows) for rows in seed.values())


def import_package(database, package, sources, plan):
    files = {"df:plan3y": plan}
    for key, pattern in (("df:1.5", "данные 1.5*.xlsx"), ("df:3.3", "данные 3.3*.xlsx"),
                         ("df:2025", "ЛабНОЦ 2025*.xlsx"), ("df:report2024", "ЛабНОЦ_2025_ИТОГ*.docx")):
        files[key], = sources.glob(pattern)
    raw = package.read_bytes()
    with closing(pair.connect(database)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if pair.contract(db) != (pair.HEAD, True):
            raise ValueError("Сначала обновите пару через workspace_pair.adopt")
        pair.recover(db, database.with_suffix(".kmz"))
        from .odses_profiles import register_questions
        count = load(db, raw, files)
        register_questions(db, pair.digest(raw))
        return count


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("database", "package", "sources", "plan"):
        parser.add_argument(argument, type=Path)
    print("Добавлено строк:", import_package(**vars(parser.parse_args())))
