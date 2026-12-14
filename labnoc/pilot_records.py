"""Чтение разделов SQLite и сохранение выборки."""
import json
import sqlite3
from contextlib import closing

from openpyxl import Workbook
from . import equipment, odses_profiles, odses_exchange, odses_review

ODSES = {
    equipment.REGISTRY: (equipment.UNIT_HEADERS, equipment.UNITS),
    equipment.HISTORY: (equipment.HEADERS, equipment.USES + " ORDER BY s.recorded DESC,e.inventory_no"),
    "ODSES · Опыты": (
        ("Код", "Название", "Цель", "Условия", "UUID", "Редакция"),
        """SELECT e.code,e.title,e.purpose,e.conditions_text,i.uuid,e.batch
           FROM odses_experiment e JOIN odses_identity i
             ON i.batch=e.batch AND i.experiment_id=e.id ORDER BY e.code,e.batch"""),
    "ODSES · Наблюдения": (
        ("Код", "Вариант", "Показатель", "Значение", "Единица", "Ячейка", "Источник",
         "Формула", "Делянка", "Требует проверки", "Редакция"),
        """SELECT e.code,c.source_label,t.label_ru,o.value,o.unit,o.cell_ref,d.path,
                  o.derived_formula,o.plot_id,o.needs_review,o.batch
           FROM odses_observation o
           JOIN odses_experiment e ON e.batch=o.batch AND e.id=o.experiment_id
           JOIN odses_design_cell c ON c.batch=o.batch AND c.id=o.design_cell_id
           JOIN odses_ontology_term t ON t.batch=o.batch AND t.id=o.response_term_id
           LEFT JOIN odses_data_file d ON d.batch=o.batch AND d.id=o.data_file_id
           ORDER BY e.code,c.variant_no,o.cell_ref"""),
    "ODSES · Вопросы авторам": (
        ("Код", "Адрес", "Вопрос", "Роль", "Состояние", "Ответ", "Редакция"),
        """SELECT e.code,q.entity_id,q.question,q.addressee_role,q.status,q.answer,q.batch
           FROM odses_review_question q LEFT JOIN odses_experiment e
             ON e.batch=q.batch AND e.id=q.experiment_id
           UNION ALL SELECT s.title,e.inventory_no,q.question,'автор',q.status,q.answer,s.id
           FROM equipment_question q JOIN equipment_affiliation a ON a.id=q.affiliation_id
           JOIN equipment_unit e ON e.id=a.unit_id JOIN equipment_use u ON u.affiliation_id=a.id
           JOIN equipment_set s ON s.id=u.set_id ORDER BY 1,2"""),
}
SECTIONS = ("ИПБС 2024", "Диаграммы 2025", "Сотрудники КЕК", *ODSES, odses_profiles.SECTION, odses_profiles.HISTORY, odses_exchange.ORDERS, odses_exchange.RETURNS, odses_review.HISTORY)


def records(path, section):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if section == odses_review.HISTORY:
            return odses_review.history(db)
        if section == odses_exchange.ORDERS:
            return odses_exchange.orders(db)
        if section == odses_exchange.RETURNS:
            return odses_exchange.receipts(db)
        if section == odses_profiles.SECTION:
            return odses_profiles.overview(db)
        if section == odses_profiles.HISTORY:
            return odses_profiles.history(db)
        if section in ODSES:
            headers, sql = ODSES[section]
            return headers, list(db.execute(sql))
        if section == SECTIONS[0]:
            return ("Металл", "Форма", "Уровень", "ИПБС, %", "Лист", "Ячейка", "Блок Word", "Редакция"), list(
                db.execute("SELECT metal,form,level,value,sheet,cell,block,revision FROM observation ORDER BY revision,row_num,col_num,component"))
        if section == SECTIONS[1]:
            rows = []
            for source, payload in db.execute("SELECT source,payload FROM chart_point_2025 ORDER BY source,part,series,point_index"):
                r = json.loads(payload)
                rows.append((r["figure"], r["variant"], r["indicator"], r["series"], float(r["chart_raw"]),
                             r["sheet"], ", ".join(r["cells"]), source))
            return ("Рисунок", "Вариант", "Показатель", "Ряд", "Значение диаграммы", "Лист", "Ячейки", "Источник"), rows
        rows = []
        for uid, name, payload, source in db.execute("SELECT uuid,name,payload,source FROM kek_person ORDER BY name,source"):
            p = json.loads(payload)
            org = ", ".join(dict.fromkeys(c["Организация / подразделение"] for c in p["contributions"]))
            rows.append((name, uid, org, p["code"], p["status"], len(p["contributions"]), p["row"], source))
        return ("ФИО", "UUID7", "Подразделение", "Код", "Статус источника", "Строк вклада", "Строка wel-card", "Источник"), rows


def save_book(path, headers, rows):
    book = Workbook()
    sheet = book.active
    sheet.title = "Выборка"
    for row in (headers, *rows):
        sheet.append(row)
        for cell in sheet[sheet.max_row]:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    from .measurement_book import attach_data
    values = []
    for row in rows:
        if headers[0] == "Металл":
            metal, form, level, value, source, address, block, revision = row
            values.append((f"{revision}/{source}!{address}", f"{metal} · {form} · {level}",
                           "Чернозем обыкновенный", "ИПБС", "агрегат", None, "среднее", None, value, "%"))
        elif headers[0] == "Рисунок":
            figure, variant, indicator, series, value, source, address, digest = row
            values.append((f"{digest}/{figure}/{series}/{indicator}/{address}", variant, "Указана в источнике",
                           indicator, "опубликованное значение", None, None, None, value, None))
    attach_data(book, "Выборка · " + headers[0], values)
    book.save(path)
