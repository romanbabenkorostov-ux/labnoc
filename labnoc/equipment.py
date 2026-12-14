"""Реестр оборудования и составы опытов на конкретную дату."""
from contextlib import closing
from datetime import date, datetime, timezone
from html import escape
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
import json

from . import workspace_pair as pair
from .experiment_identity import is_uuid7

REGISTRY = "Оборудование"
HISTORY = "Оборудование · История"
PASSPORTS = "ODSES · Опыты"
UNITS = """SELECT e.inventory_no,e.name,o.name,e.accounted_on,e.id,o.id,s.filename,s.sheet,
                  e.source_row,e.source_digest FROM equipment_unit e JOIN organization o ON o.id=e.listed_org
           LEFT JOIN equipment_source s ON e.source_digest=s.digest ORDER BY e.inventory_no,e.id"""
UNIT_HEADERS = ("Инв. номер", "Прибор", "Организация по ведомости", "Принят к учёту",
                "UUID прибора", "UUID организации", "Файл", "Лист", "Строка", "SHA-256")
HEADERS = ("Опыт", "Дата набора", "Инв. номер", "Прибор", "Организация на дату", "С", "По",
           "Основание", "Назначение", "Методика", "Настройки", "Оператор", "UUID прибора",
           "UUID организации", "UUID опыта", "Редакция опыта", "UUID набора", "Записано UTC")
USES = """SELECT s.title,s.used_on,e.inventory_no,e.name,o.name,a.used_from,a.used_to,
                 a.confirmation_basis,u.purpose,u.method_id,u.settings,u.operator_id,e.id,o.id,
                 s.experiment_uuid,s.revision,s.id,s.recorded
          FROM equipment_set s JOIN equipment_use u ON s.id=u.set_id
          JOIN equipment_affiliation a ON a.id=u.affiliation_id
          JOIN equipment_unit e ON e.id=a.unit_id JOIN organization o ON o.id=a.organization_id"""


def seed(database, workbook):
    from openpyxl import load_workbook
    from io import BytesIO

    ids = json.loads((Path(__file__).resolve().parents[1] / "spec/equipment-ids.json").read_text("utf8"))
    raw = workbook.read_bytes()
    digest = pair.digest(raw)
    if digest != ids["sha256"]:
        raise ValueError("Для новой ведомости требуется сверка инвентарных номеров и UUID")
    org = ids["organization"]
    with closing(load_workbook(BytesIO(raw), read_only=True)) as book, closing(pair.connect(database)) as db, db:
        sheet = book["Оборудование"]
        rows = iter(sheet.values)
        if next(rows) != ("Инвентарный номер", "Наименование оборудования", "Дата принятия к учету", "Организация"):
            raise ValueError("Изменены заголовки ведомости")
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT INTO organization VALUES (?,?,?) ON CONFLICT(id) DO NOTHING", (org, "ЮФУ", "юфу"))
        db.execute("INSERT INTO equipment_source VALUES (?,?,?) ON CONFLICT(digest) DO NOTHING",
                   (digest, workbook.name, sheet.title))
        added = 0
        for n, (uid, row) in enumerate(zip(ids["units"], rows, strict=True), 2):
            number, name, when, owner = row
            if owner != "ЮФУ" or not is_uuid7(uid) or not name or not number:
                raise ValueError(f"Проверьте строку {n}")
            if isinstance(when, str):
                when = datetime.strptime(when, "%d.%m.%Y")
            fields = (uid, str(number), name, org, when.date().isoformat(), digest, n)
            added += db.execute("INSERT INTO equipment_unit VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
                                fields).rowcount
            if db.execute("SELECT * FROM equipment_unit WHERE id=?", (uid,)).fetchone() != fields:
                raise ValueError(f"Конфликт UUID в строке {n}")
    return added


def organization(db, name):
    name = " ".join(name.split())
    if not name:
        raise ValueError("Укажите организацию.")
    normalized = name.casefold()
    db.execute("INSERT INTO organization VALUES (?,?,?) ON CONFLICT(normalized) DO NOTHING",
               (str(uuid5(NAMESPACE_URL, "urn:labnoc:organization:" + normalized)), name, normalized))
    return db.execute("SELECT id FROM organization WHERE normalized=?", (normalized,)).fetchone()[0]


def add_unit(path, number, name, org):
    if not number.strip() or not name.strip():
        raise ValueError("Укажите инвентарный номер и название.")
    with closing(pair.connect(path)) as db, db:
        owner = organization(db, org)
        uid = pair.uuid7()
        if db.execute("SELECT 1 FROM equipment_unit WHERE listed_org=? AND inventory_no=?",
                      (owner, number.strip())).fetchone():
            raise ValueError("В этой организации уже есть прибор с таким инвентарным номером.")
        db.execute("INSERT INTO equipment_unit(id,inventory_no,name,listed_org) VALUES (?,?,?,?)",
                   (uid, number.strip(), name.strip(), owner))
    return uid


def latest(db, uid, revision):
    row = db.execute("""SELECT id FROM equipment_set WHERE experiment_uuid=? AND revision=?
                        ORDER BY recorded DESC,id DESC LIMIT 1""", (uid, revision)).fetchone()
    return row[0] if row else None


def contents(db, identifier):
    return db.execute(USES + " WHERE s.id=? ORDER BY e.inventory_no,e.id", (identifier,)).fetchall()


def save(path, uid, revision, common, items, previous=None):
    if not items or len({item[0] for item in items}) != len(items):
        raise ValueError("Выберите хотя бы один прибор без повторений.")
    common = date.fromisoformat(common).isoformat()
    with closing(pair.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        passport = db.execute("""SELECT e.title FROM odses_identity i JOIN odses_experiment e
            ON i.batch=e.batch AND i.experiment_id=e.id WHERE i.uuid=? AND i.batch=?""", (uid, revision)).fetchone()
        if passport:
            title = passport[0]
        else:
            card = db.execute("""SELECT h.manifest FROM html_package h JOIN experiment_identity i
                ON i.alias=h.filename WHERE i.uuid=? AND h.id=?""", (uid, revision)).fetchone()
            if not card:
                raise ValueError("Редакция опыта не найдена.")
            title = json.loads(card[0])["lab:title"]
        if latest(db, uid, revision) != previous:
            raise ValueError("Набор изменён. Откройте его заново.")
        sid = pair.uuid7()
        db.execute("INSERT INTO equipment_set VALUES (?,?,?,?,?,?)",
                   (sid, uid, revision, title, common, datetime.now(timezone.utc).isoformat()))
        for unit, name, start, end, basis, purpose, method, settings, operator in items:
            try:
                start = date.fromisoformat(start or common).isoformat()
                end = date.fromisoformat(end or start).isoformat()
            except ValueError as exc:
                raise ValueError("Укажите дату в формате ГГГГ-ММ-ДД.") from exc
            if end < start or not basis.strip():
                raise ValueError("Проверьте даты и основание подтверждения для каждого прибора.")
            org = organization(db, name)
            aid = pair.uuid7()
            db.execute("INSERT INTO equipment_affiliation VALUES (?,?,?,?,?,?)",
                       (aid, unit, org, start, end, basis.strip()))
            db.execute("INSERT INTO equipment_use VALUES (?,?,?,?,?,?)",
                       (sid, aid, purpose, method, settings, operator))
            conflict = db.execute("""SELECT DISTINCT o.name FROM equipment_affiliation a
                JOIN organization o ON o.id=a.organization_id WHERE unit_id=? AND organization_id<>?
                AND used_from<=? AND used_to>=?""", (unit, org, end, start)).fetchall()
            if conflict:
                question = f"Уточните принадлежность за {start} — {end}. Указаны " + ", ".join(
                    [name, *(r[0] for r in conflict)])
                db.execute("INSERT INTO equipment_question(id,affiliation_id,question) VALUES (?,?,?)",
                           (pair.uuid7(), aid, question))
    return sid


def html(db, sid):
    from .portable_html import pack
    rows = contents(db, sid)
    if not rows:
        raise ValueError("Сначала сохраните набор оборудования.")
    title = "Оборудование · " + rows[0][0]
    body = '<!doctype html><html lang="ru"><meta charset="utf-8"><body><h1>' + escape(title) + '</h1>'
    for row in rows:
        body += "<table>" + "".join(f"<tr><th>{label}</th><td>{escape(str(value or ''))}</td></tr>"
                                   for label, value in zip(HEADERS, row)) + "</table><hr>"
    return pack(body, sid + ".html", title, [], [])
