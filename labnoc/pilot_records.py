"""Чтение разделов SQLite и сохранение выборки."""
import json
import sqlite3
from contextlib import closing

from openpyxl import Workbook
from . import equipment, odses_profiles, odses_exchange, odses_review, method_drafts

DERIVED_FROM = """
    FROM odses_derived_result r
    JOIN odses_experiment e ON e.batch=r.batch AND e.id=r.experiment_id
    LEFT JOIN odses_ontology_term soil ON soil.batch=r.batch AND soil.id=r.soil_term_id
    LEFT JOIN odses_ontology_term t ON t.batch=r.batch AND t.id=r.response_term_id
    LEFT JOIN odses_data_file d ON d.batch=r.batch AND d.id=r.data_file_id
"""
THRESHOLDS = "ODSES · Архивные нормативы"
SUMMARIES = "ODSES · Сводки"

QUESTIONS = "ODSES · Вопросы авторам"
ODSES = {
    "ODSES · Методики": (
        method_drafts.HEADERS,
        """SELECT m.title,t.label_ru,m.unit,m.standard_ref,m.description,m.equipment_class,m.id,m.batch
           FROM odses_method m LEFT JOIN odses_ontology_term t ON t.id=m.result_term_id AND t.batch=m.batch
           ORDER BY m.title,m.batch,m.id"""),
    method_drafts.SECTION: (
        (*method_drafts.FIELDS, "Источник", "Адрес", "SHA-256 файла", "Код карточки"),
        """SELECT d.title,d.indicator,d.unit,d.document,d.description,d.equipment_class,d.method_key,d.edition,
                  d.details,d.question,o.filename,o.address,o.digest,d.id
           FROM method_draft d JOIN method_origin o ON d.id=o.draft ORDER BY d.title,d.indicator,d.id,o.filename,o.address"""),
    THRESHOLDS: (
        ("Код", "Почва", "Объект", "Показатель", "Шкала", "Класс", "От", "До", "Единица",
         "Включая нижнюю границу", "Включая верхнюю границу", "Фон", "Ячейка", "Источник",
         "Требует проверки", "Примечание", "Ключ", "Редакция"),
        """SELECT e.code,soil.label_ru,r.subject_label,t.label_ru,sc.title,r.class_label,
                  r.lower,r.upper,r.unit,r.lower_inclusive,r.upper_inclusive,r.background_value,
                  r.cell_ref,d.path,r.needs_review,r.review_note,r.id,r.batch""" + DERIVED_FROM + """
           LEFT JOIN odses_scale_step step ON step.batch=r.batch AND step.id=r.scale_step_id
           LEFT JOIN odses_scale sc ON sc.batch=step.batch AND sc.id=step.scale_id
           WHERE r.kind='threshold' ORDER BY e.code,r.batch,soil.label_ru,r.subject_label,step.ord,r.id"""),
    SUMMARIES: (
        ("Код", "Почва", "Объект", "Показатель", "Вид сводки", "Значение", "Единица", "Формула",
         "Ячейка", "Источник", "Исходные наблюдения", "Требует проверки", "Примечание", "Ключ", "Редакция"),
        """SELECT e.code,soil.label_ru,r.subject_label,t.label_ru,
                  CASE r.kind WHEN 'mean_over_levels' THEN 'Среднее по уровням'
                              WHEN 'index' THEN 'Индекс' ELSE 'Не указан' END,
                  r.value,r.unit,r.formula,r.cell_ref,d.path,
                  (SELECT group_concat(origin, char(10)) FROM (
                      SELECT o.id || ' · ' || coalesce(f.path,'') || ' · ' || coalesce(o.cell_ref,'') AS origin
                      FROM odses_derived_result_source s
                      JOIN odses_observation o ON o.batch=s.batch AND o.id=s.observation_id
                      LEFT JOIN odses_data_file f ON f.batch=o.batch AND f.id=o.data_file_id
                      WHERE s.batch=r.batch AND s.derived_result_id=r.id ORDER BY o.id)),
                  r.needs_review,r.review_note,r.id,r.batch""" + DERIVED_FROM + """
           WHERE r.kind IS NOT 'threshold' ORDER BY e.code,r.batch,r.id"""),
    equipment.REGISTRY: (equipment.UNIT_HEADERS, equipment.UNITS),
    equipment.HISTORY: (equipment.HEADERS, equipment.USES + " ORDER BY s.recorded DESC,s.id DESC,e.inventory_no,e.id"),
    "ODSES · Опыты": (
        ("Код", "Название", "Цель", "Условия", "UUID", "Редакция"),
        """SELECT e.code,e.title,e.purpose,e.conditions_text,i.uuid,e.batch
           FROM odses_experiment e JOIN odses_identity i
             ON i.batch=e.batch AND i.experiment_id=e.id ORDER BY e.code,e.batch"""),
    "ODSES · Наблюдения": (
        ("Код", "Вариант", "Показатель", "Значение", "Единица", "Ячейка", "Источник",
         "Формула", "Делянка", "Требует проверки", "Вид значения", "Уровень", "Ключ", "Редакция"),
        """SELECT e.code,c.source_label,t.label_ru,o.value,o.unit,o.cell_ref,d.path,
                  o.derived_formula,o.plot_id,o.needs_review,
                  CASE o.value_kind WHEN 'raw' THEN 'Первичное' WHEN 'derived' THEN 'Расчётное'
                       WHEN 'normalized_to_control' THEN 'Нормировано к контролю'
                       WHEN 'mean_parallel' THEN 'Среднее по параллелям'
                       WHEN 'mean_plot' THEN 'Среднее по делянкам' ELSE 'Не указан' END,
                  CASE o.aggregation_level WHEN 'plot' THEN 'Делянка' WHEN 'parallel' THEN 'Параллель'
                       ELSE 'Неизвестен' END,o.id,o.batch
           FROM odses_observation o
           JOIN odses_experiment e ON e.batch=o.batch AND e.id=o.experiment_id
           JOIN odses_design_cell c ON c.batch=o.batch AND c.id=o.design_cell_id
           JOIN odses_ontology_term t ON t.batch=o.batch AND t.id=o.response_term_id
           LEFT JOIN odses_data_file d ON d.batch=o.batch AND d.id=o.data_file_id
           ORDER BY e.code,c.variant_no,o.cell_ref"""),
    QUESTIONS: (
        ("Код", "Адрес", "Вопрос", "Роль", "Исходный статус", "Ответ", "Записано ответов",
         "Источник", "Редакция", "Ключ вопроса"),
        """WITH questions(code,address,question,role,status,answer,kind,edition,target) AS (
           SELECT e.code,q.entity_id,q.question,q.addressee_role,q.status,q.answer,'ODSES',q.batch,q.id
           FROM odses_review_question q LEFT JOIN odses_experiment e
             ON e.batch=q.batch AND e.id=q.experiment_id
           UNION ALL SELECT s.title,e.inventory_no,q.question,'автор',q.status,q.answer,'Прибор',s.id,q.id
           FROM equipment_question q JOIN equipment_affiliation a ON a.id=q.affiliation_id
           JOIN equipment_unit e ON e.id=a.unit_id JOIN equipment_use u ON u.affiliation_id=a.id
           JOIN equipment_set s ON s.id=u.set_id
           UNION ALL SELECT d.title,d.method_key,q.question,'автор',q.status,q.answer,'Методика',d.id,q.question
           FROM method_question q JOIN method_draft d ON d.id=q.draft)
           SELECT code,address,question,role,status,answer,
             (SELECT count(*) FROM question_reply r WHERE r.kind=q.kind AND r.edition=q.edition
                AND r.target=q.target),kind,edition,target FROM questions q ORDER BY 1,2,3"""),
}
SECTIONS = ("ИПБС 2024", "Диаграммы 2025", "Сотрудники КЕК", *ODSES, odses_profiles.SECTION, odses_profiles.HISTORY, odses_exchange.ORDERS, odses_exchange.RETURNS, odses_review.HISTORY)


def replies(db, row):
    return db.execute("""SELECT recorded,source,reply,id FROM question_reply
        WHERE kind=? AND edition=? AND target=? ORDER BY recorded,id""", row[-3:]).fetchall()


def add_reply(path, row, history, source, answer):
    from . import workspace_pair as pair
    if not source.strip() or not answer.strip():
        raise ValueError("Укажите источник и текст ответа.")
    with closing(pair.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if row not in db.execute(ODSES[QUESTIONS][1]) or replies(db, row) != history:
            raise ValueError("Перечень вопросов или ответов изменился. Откройте раздел заново.")
        db.execute("""INSERT INTO question_reply VALUES (?,?,?,?,strftime('%Y-%m-%d %H:%M:%f','now'),?,?)""",
                   (pair.uuid7(), *row[-3:], source.strip(), answer.strip()))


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
