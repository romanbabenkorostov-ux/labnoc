"""Выдача и проверка задания из сохранённого поиска ССР."""
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO
import json
from uuid import UUID, uuid5

from openpyxl import Workbook, load_workbook
from openpyxl.styles import PatternFill
from openpyxl.utils import get_column_letter

from . import equipment, odses_review, workspace_pair as pair
from .order_return import RESULT_HEADERS, validated_rows
from .result_value import describe_result

PASSPORT = "Паспорт и роли"
ENVIRONMENT = "Среда-окружение"
DESIGN = "Сущность-степени свободы"
REACTION = "Реакция-эффекты"
SHEETS = (PASSPORT, ENVIRONMENT, DESIGN, REACTION)
ORDERS = "ODSES · Задания"
RETURNS = "ODSES · Возвраты"
FIELDS = {
    "project": "Проект", "author": "Постановщик", "executor": "Исполнитель",
    "hypothesis": "Гипотеза", "goal": "Цель или поисковый характер",
    "indicator": "Показатель", "unit": "Единица", "method": "Методика",
    "axes": "Оси", "variants": "Варианты по строкам", "control": "Контроль",
    "environment": "Условия по строкам", "questions": "Вопросы исполнителю",
}


def draft(path, row):
    with closing(pair.connect(path, True)) as db:
        criteria, snapshot = db.execute("SELECT criteria,matches FROM observation_search WHERE id=?",
                                        (row[-1],)).fetchone()
    criteria = json.loads(criteria)
    profile = json.loads(snapshot)["profile"]
    if profile.get("incoming"):
        from .incoming_request import fields
        return fields(profile["incoming"])
    questions = list(profile["issues"])
    if row[8]:
        questions.extend(row[8].split(" / "))
    return dict(indicator=row[5] or criteria["indicator"], unit=row[7] or "",
                variants=criteria["substance"], environment="\n".join(profile["values"]),
                axes="\n".join(profile["axes"]), control=criteria["substance"] if profile["control"] else "",
                questions="\n".join(dict.fromkeys(questions)))


def slots(plan):
    for index, variant in enumerate(plan["variants"].splitlines(), 1):
        for plot in range(1, plan["plots"] + 1):
            for parallel in range(1, plan["parallels"] + 1):
                yield [variant, plot, f"{index}-{plot}", parallel]


def plan_rows(uid, plan):
    if "assignment" in plan:
        return plan["assignment"]["rows"]
    namespace = UUID(uid)
    rows = []
    for variant, plot, sample, parallel in plan["selection"] if "selection" in plan else slots(plan):
        index = sample.split("-")[0]
        key = str(uuid5(namespace, f"{index}/{plot}/{parallel}"))
        rows.append([key, variant, plot, sample, parallel])
    return rows


def layout(uid, plan):
    rows = plan_rows(uid, plan)
    sheets = {
        PASSPORT: [["Задание", uid], ["Версия", "ODSES 4.1"], ["Поиск", plan["search_id"]]]
                  + [[label, plan[k] or None] for k, label in FIELDS.items()
                     if k not in ("environment", "variants")]
                  + ([["Серия опыта", plan["matrix"]["series"]], ["Срок", plan["matrix"]["term"]],
                      ["Версия шаблона SHA-256", pair.digest(plan["matrix"]["template"].encode())]]
                     if "matrix" in plan else [])
                  + ([[label, plan["assignment"][key]] for label, key in
                      (("Общее задание", "root"), ("Роль", "role"), ("UUID участника", "person"))]
                     if "assignment" in plan else [])
                  + ([["Оборудование", *equipment.HEADERS]] if plan.get("equipment") else [])
                  + [[f"Прибор {n}", *(v or None for v in row)]
                     for n, row in enumerate(plan.get("equipment", []), 1)],
        ENVIRONMENT: [["Ключ", "Задано", "Факт", "Пояснение отклонения или пропуска"]]
                     + [[str(i), text, None, None] for i, text in enumerate(plan["environment"].splitlines(), 1)],
        DESIGN: [["Ключ строки", "Вариант", "Делянка", "Проба", "Параллель"]] + rows,
        REACTION: [[*RESULT_HEADERS, "Проба", "Параллель", "Показатель", "Единица"]]
                  + [[key, variant, plot, None, None, sample, parallel, plan["indicator"], plan["unit"]]
                     for key, variant, plot, sample, parallel in rows],
    }
    if plan.get("course34"):
        from .soil_course import instructions
        instructions(sheets, plan)
    return sheets


def workbook(uid, plan):
    with closing(Workbook()) as book:
        book.remove(book.active)
        for title, rows in layout(uid, plan).items():
            sheet = book.create_sheet(title)
            sheet.freeze_panes = "A2" if plan.get("course34") else "B2"
            for n, row in enumerate(rows, 1):
                sheet.append(row)
                for col in range(1, len(row) + 1):
                    cell = sheet.cell(n, col)
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
                    elif cell.value is None and title in (REACTION, ENVIRONMENT):
                        cell.fill = PatternFill("solid", fgColor="FFF2BE")
            for i in range(1, sheet.max_column + 1):
                sheet.column_dimensions[get_column_letter(i)].width = {1: 40, 2: 65, 5: 38}.get(i, 22)
            if title != PASSPORT:
                sheet.auto_filter.ref = sheet.dimensions
            if plan.get("course34"):
                from .soil_course import navigation
                navigation(sheet)
        stream = BytesIO()
        book.save(stream)
        return stream.getvalue()


def prepare(database, search_id, fields):
    plan = {key: fields.get(key, "").strip() for key in FIELDS}
    for key, label in FIELDS.items():
        if not plan[key] and key not in ("hypothesis", "questions", "control"):
            raise ValueError(f"Заполните поле «{label}»")
        if len(plan[key]) > 32767:
            raise ValueError(f"Слишком длинное поле «{label}»")
    for key in ("variants", "environment"):
        lines = [s.strip() for s in plan[key].splitlines() if s.strip()]
        if len(lines) != len(set(lines)):
            raise ValueError(f"Повтор строки в поле «{FIELDS[key]}»")
        plan[key] = "\n".join(lines)
    plan.update(search_id=search_id, plots=fields["plots"], parallels=fields["parallels"])
    if any(type(n) is not int or n < 1 for n in (plan["plots"], plan["parallels"])):
        raise ValueError("Укажите положительные числа повторностей и параллелей")
    if len(plan["variants"].splitlines()) * plan["plots"] * plan["parallels"] > 1048575:
        raise ValueError("Число строк превышает вместимость листа Excel")
    if fields.get("equipment_set"):
        with closing(pair.connect(database, True)) as db:
            plan["equipment"] = equipment.contents(db, fields["equipment_set"])
        if not plan["equipment"]:
            raise ValueError("Выбранный набор оборудования не найден.")
    return plan


def issue(database, search_id, fields, folder):
    return issue_plan(database, prepare(database, search_id, fields), folder)


def issue_plan(database, plan, folder):
    uid = pair.uuid7()
    content = workbook(uid, plan)
    output = folder / (uid + ".xlsx")
    created = False
    try:
        with closing(pair.connect(database)) as db, db:
            search = plan["search_id"]
            if "assignment" in plan:
                search, = db.execute("SELECT search_id FROM odses_order WHERE id=?",
                                     (plan["assignment"]["root"],)).fetchone()
            elif "matrix" in plan:
                from .odses_matrix import check_new
                db.execute("BEGIN IMMEDIATE")
                check_new(db, plan, uid)
                previous = db.execute("""SELECT search_id FROM odses_order
                    WHERE id=? OR json_extract(plan,'$.matrix.series')=? LIMIT 1""",
                    (plan["matrix"]["series"], plan["matrix"]["series"])).fetchone()
                if previous:
                    search = previous[0]
            db.execute("INSERT INTO odses_order VALUES (?,?,?,?,?)",
                       (uid, search, datetime.now(timezone.utc).isoformat(), pair.dumps(plan), content))
            with output.open("xb") as stream:
                created = True
                stream.write(content)
    except Exception:
        if created:
            output.unlink(missing_ok=True)
        raise
    return output


KINDS = {"numeric": "Число", "text": "Текст", "missing": "Пропуск",
         "upperBound": "Верхняя граница", "belowLOD": "Ниже LOD", "belowLOQ": "Ниже LOQ"}


def verify(book, uid, plan, *, issues=None):
    if set(book.sheetnames) != set(SHEETS):
        raise ValueError("Проверьте четыре листа ODSES 4.1")
    actual = {}
    for title, rows in layout(uid, plan).items():
        sheet = book[title]
        expected = {r[0]: r for r in rows[1:]}
        editable = {ENVIRONMENT: (2, 3), REACTION: (3, 4)}.get(title, ())
        for n, cells in enumerate(sheet.iter_rows(), 1):
            values = [c.value for c in cells]
            if all(x is None for x in values):
                continue
            if any(c.data_type in ("f", "e") for c in cells):
                raise ValueError(f"{title}, строка {n} — формула или ошибка Excel")
            original = rows[0] if n == 1 else expected.pop(values[0], None)
            if not original or len(values) < len(original) or any(
                    x is not None for x in values[len(original):]) or any(
                    values[i] != x for i, x in enumerate(original) if i not in editable):
                raise ValueError(f"{title}, строка {n} — изменён план или ключ")
            if title == ENVIRONMENT and n > 1:
                if any(type(x) not in (str, int, float) for x in values[2:4] if x is not None):
                    error = f"{title}!C{n}: укажите факт и пояснение как число или текст"
                    if issues is None:
                        raise ValueError(error)
                    issues.append(error)
                elif all(x is None or not str(x).strip() for x in values[2:4]):
                    error = f"{title}!C{n}: укажите факт или причину пропуска в D{n}"
                    if issues is None:
                        raise ValueError(error)
                    issues.append(error)
                actual[values[0]] = values[2:4]
        if expected or sheet.cell(1, 1).value != rows[0][0]:
            raise ValueError(f"{title} — отсутствуют строки задания")
    keys = {key: (variant, plot) for key, variant, plot, _, _ in plan_rows(uid, plan)}
    try:
        results = validated_rows(book[REACTION], keys, issues=issues)
    except ValueError as exc:
        raise ValueError(str(exc).replace("Результаты!", REACTION + "!")) from exc
    return actual, results


def order_id(book):
    if PASSPORT not in book.sheetnames:
        raise ValueError(f"Нет листа «{PASSPORT}». Восстановите его из выданной книги.")
    return book[PASSPORT]["B1"].value


def check(database, source, *, summary=None):
    if source.suffix.lower() != ".xlsx":
        return None
    content = source.read_bytes()
    with closing(load_workbook(BytesIO(content))) as book:
        if REACTION not in book.sheetnames:
            return None
        with closing(pair.connect(database, True)) as db:
            uid = order_id(book)
            record = db.execute("SELECT plan FROM odses_order WHERE id=?", (uid,)).fetchone()
            if not record:
                raise ValueError("Неизвестный идентификатор задания ODSES")
            plan = json.loads(record[0])
            issues = []
            actual, results = verify(book, uid, plan, issues=issues)
            if summary is not None and not issues:
                from .odses_team import preview
                summary.append(preview(db, uid, plan, actual, results))
            counts = Counter(KINDS[describe_result(json.loads(row["value"]))["result:kind"]] for row in results)
            return counts, issues, pair.digest(content)


def receive(database, source, *, expected_digest=None):
    content = source.read_bytes()
    if expected_digest is not None and pair.digest(content) != expected_digest:
        raise ValueError("Книга изменилась после проверки. Проверьте её ещё раз.")
    with closing(load_workbook(BytesIO(content))) as book:
        if REACTION not in book.sheetnames:
            return None
        uid = order_id(book)
        digest = pair.digest(content)
        with closing(pair.connect(database)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            record = db.execute("SELECT plan FROM odses_order WHERE id=?", (uid,)).fetchone()
            if not record:
                raise ValueError("Неизвестный идентификатор задания ODSES")
            actual, rows = verify(book, uid, json.loads(record[0]))
            return store_return(db, uid, source.name, content, actual, rows)


def store_return(db, uid, filename, content, actual, rows, *, original=None):
    """Адрес строки у пересохранённой книги может отличаться от первой копии."""
    digest = pair.digest(content)
    stamp = datetime.now(timezone.utc).isoformat()
    equivalent = digest
    for saved, facts, results in db.execute(
            "SELECT digest,actual,results FROM odses_receipt WHERE order_id=? ORDER BY received,digest", (uid,)):
        if saved == digest or (json.loads(facts) == actual and row_values(json.loads(results)) == row_values(rows)):
            equivalent = saved
            break
    else:
        db.execute("INSERT INTO odses_receipt VALUES (?,?,?,?,?,?,?)",
                   (digest, uid, stamp, filename, content, pair.dumps(actual), pair.dumps(rows)))
    raw = original if original is not None else content
    delivery = pair.digest(raw)
    keep = delivery != equivalent and not db.execute(
        "SELECT 1 FROM odses_delivery WHERE digest=? AND original IS NOT NULL", (delivery,)).fetchone()
    db.execute("INSERT INTO odses_delivery VALUES (?,?,?,?,?,?)",
               (pair.uuid7(), stamp, filename, delivery, equivalent, raw if keep else None))
    return equivalent


def row_values(rows):
    return {r["key"]: (json.loads(r["value"]), r["note"]) for r in rows}


def orders(db):
    headers = ("Выдано UTC", "Проект", "Гипотеза", "Цель", "Условия", "Варианты", "Показатель",
               "Методика", "Делянок на вариант", "Параллелей", "Исполнитель", "Роль",
               "Общее задание", "Срок", "Серия опыта", "Приборов", "Задание")
    rows = []
    for uid, issued, raw in db.execute("SELECT id,issued,plan FROM odses_order ORDER BY issued DESC"):
        plan = json.loads(raw)
        part = plan.get("assignment", {})
        rows.append((issued, plan["project"], plan["hypothesis"], plan["goal"], plan["environment"],
                     plan["variants"], plan["indicator"], plan["method"], plan["plots"], plan["parallels"],
                     plan["executor"], part.get("role"), part.get("root"), plan.get("matrix", {}).get("term"),
                     plan.get("matrix", {}).get("series"), len(plan.get("equipment", [])), uid))
    return headers, rows


def order_card(database, uid):
    from base64 import b64encode
    from html import escape
    from .portable_html import pack

    with closing(pair.connect(database, True)) as db:
        record = db.execute("SELECT plan,workbook,issued FROM odses_order WHERE id=?", (uid,)).fetchone()
    if not record:
        raise ValueError("Задание не найдено")
    plan, content = json.loads(record[0]), record[1]
    title = escape("План опыта · " + plan["project"])
    body = ['<!doctype html><html lang="ru"><meta charset="utf-8">',
            '<style>body{font:16px sans-serif;max-width:60em;margin:2em auto}th,td{text-align:left;'
            'padding:.4em;vertical-align:top;white-space:pre-wrap;border-bottom:1px solid #ccc}</style>',
            f'<title>{title}</title><body><h1>{title}</h1><p>Задание {escape(uid)}</p><table>']
    for key, label in {**FIELDS, "plots": "Делянок на вариант", "parallels": "Параллелей на пробу"}.items():
        if plan[key]:
            body.append(f"<tr><th>{label}</th><td>{escape(str(plan[key]))}</td></tr>")
    body.append("</table>")
    if "matrix" in plan:
        from .odses_conclusion import table
        body.append(f'<h2>Срок · {escape(plan["matrix"]["term"])}</h2>')
        body.append(table(("Вариант", "Делянка", "Проба", "Параллель"),
                          (row[1:] for row in plan_rows(uid, plan))))
    if "assignment" in plan:
        part = plan["assignment"]
        body.append(f'<p>Роль · {escape(part["role"])} · {escape(part["person"])}</p>')
    if plan.get("equipment"):
        body.append("<h2>Плановое оборудование</h2><table><tr><th>Прибор</th><th>Организация</th>"
                    "<th>С</th><th>По</th><th>UUID</th></tr>")
        for item in plan["equipment"]:
            body.append("<tr>" + "".join(f"<td>{escape(item[i])}</td>" for i in (3, 4, 5, 6, 12)) + "</tr>")
        body.append("</table>")
    name = str(UUID(uid)) + ".xlsx"
    digest = pair.digest(content)
    body.append(f'<p><a download="{name}" href="data:application/vnd.openxmlformats-officedocument.'
                f'spreadsheetml.sheet;base64,{b64encode(content).decode()}">Скачать задание XLSX</a></p>'
                f'<p>SHA-256 · {digest}</p></body></html>')
    source = {"type": "SourceFile", "id": "urn:sha256:" + digest, "filename": name, "sha256": digest}
    transfer = dict(version=1, order=uid, issued=record[2], plan=plan, kind="order",
                    workbook=b64encode(content).decode("ascii"))
    return pack("".join(body), uid + ".html", "План опыта · " + plan["project"], [source], [], transfer=transfer)


def receipts(db):
    result = []
    decisions = {(receipt, key): tuple(fields)
                 for receipt, key, *fields in db.execute("""
                     SELECT receipt,row_key,status,check_outcome,status_by,reason,recorded,version
                     FROM odses_result_review ORDER BY receipt,row_key,version""")}
    for uid, digest, plan, actual, rows, filename in db.execute("""
        SELECT o.id,r.digest,o.plan,r.actual,r.results,r.filename FROM odses_receipt r
        JOIN odses_order o ON o.id=r.order_id ORDER BY r.received DESC
    """):
        plan = json.loads(plan)
        design = {r[0]: r[1:] for r in plan_rows(uid, plan)}
        facts = json.loads(actual)
        conditions = " / ".join(
            f"{line} → " + " · ".join(str(v) for v in facts[str(i)] if v is not None)
            for i, line in enumerate(plan["environment"].splitlines(), 1))
        for row in json.loads(rows):
            raw = json.loads(row["value"])
            info = describe_result(raw)
            decision = decisions.get((digest, row["key"]),
                                     ("not_measured" if raw is None else None, "not_checked", None, None, None, 0))
            result.append((uid, *design[row["key"]], plan["indicator"], raw,
                           plan["unit"], row["note"], conditions, f"{REACTION}!D{row['n']}",
                           KINDS[info["result:kind"]], info.get("result:qualifier"), info.get("result:limit"),
                           *decision, plan["method"], filename, row["key"], digest))
    return ("Задание", "Вариант", "Делянка", "Проба", "Параллель", "Показатель", "Значение",
            "Единица", "Комментарий", "План и факт", "Адрес", "Вид записи", "Квалификатор",
            "Числовой предел", *odses_review.HEADERS, "Методика", "Файл", "Ключ строки", "Квитанция"), result
