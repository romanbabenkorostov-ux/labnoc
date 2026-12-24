"""Неизменяемый внутренний выпуск по выбранным квитанциям ODSES."""
from base64 import b64encode, b64decode
from contextlib import closing
from datetime import datetime, timezone
from html import escape
from io import BytesIO
import json

from openpyxl import load_workbook

from . import odses_conclusion as conclusion, odses_exchange as exchange, odses_receipt
from . import odses_review, odses_team, odses_transfer, portable_html, research_office, workspace_pair as pair
from .experiment_identity import is_uuid7

FIELDS = ("Название исследования", "Автор выпуска", "Цель и вопросы", "Синтез результатов",
          "Ограничения и возражения")
APPLICATION = ("Запрос и участок", "Цель, сроки и ограничения", "Различия условий и недостающие измерения",
               "Альтернативы и решение специалиста либо причина отсрочки", "План работ и контроля",
               "Регламент, роли и выполненные задания", "Фактические работы и документы",
               "Исходные и контрольные измерения", "Оценка эффекта")
PROFILE = "labnoc.research/1"
HEADERS = ("Вариант", "Значение", "Показатель", "Единица", "Делянка", "Проба", "Параллель",
           "Пояснение", "Проверка", "Адрес", "Ключ строки")


def section(item):
    plan, receipt = item["plan"], item["receipt"]
    version, outcome, reason, author, recorded, base, statement = item["conclusion"]
    details = [("Проект", plan["project"]), ("Цель", plan["goal"]),
               ("Гипотеза", plan["hypothesis"] or "Поисковый опыт"), ("Методика", plan["method"]),
               ("Факторы", plan["axes"]), ("Постановщик", plan["author"]), ("Исполнитель", plan["executor"])]
    for condition in receipt["result:conditions"]:
        actual = condition["result:actual"]
        details.append(("План → факт", f'{condition["environment"]} → {actual if actual is not None else "пропуск"}'
                        + (f' · {condition["reason"]}' if condition["reason"] else "")))
    details.extend([(f"Вывод · версия {version}", outcome), ("Обоснование", reason),
                    ("Автор вывода", author + " · " + recorded)])
    if base:
        details.extend([("Сравнение", statement), ("Ключ базы", base)])
    if "matrix" in plan:
        details.append(("Шаблон", plan["matrix"]["template"]))
        details.append(("Версия шаблона SHA-256", pair.digest(plan["matrix"]["template"].encode())))
    details.extend([("Задание", receipt["result:order"]["id"]), ("Книга", item["filename"]),
                    ("Квитанция SHA-256", receipt["sources"][0]["sha256"])])
    rows = []
    baseline = None
    for i, r in enumerate(receipt["observations"], 2):
        key = r["result:row"]["id"]
        if key == base:
            baseline = i
        status = odses_review.STATUSES.get(r.get("result:status"), "Не проверено")
        if r["result:reviews"]:
            status += " · " + odses_review.OUTCOMES[r["result:outcome"]]
            status += f' · v{r["result:reviews"][-1]["result:version"]}'
        rows.append((r["result:variant"], r["value"], r["indicator"], r["unit"], r["result:plot"],
                     r["result:sample"], r["result:parallel"], r["reason"], status,
                     exchange.REACTION + "!" + r["locations"][0]["cell"], key))
    return details, HEADERS, rows, baseline


def package(data, page):
    sources = [item["receipt"]["sources"][0] for item in data["items"]]
    return portable_html.pack(page, data["id"] + ".html", data["fields"][FIELDS[0]], sources, [], transfer=data)


def render(data):
    uid, fields = data["id"], data["fields"]
    passport = [("Выпуск", uid), ("Дата UTC", data["recorded"]), ("Предыдущий выпуск", data["previous"] or "Первый"),
                ("Область передачи", "Внутри ЮФУ · исходные книги целиком")]
    passport += [(k, fields[k]) for k in (*FIELDS, *APPLICATION) if k in fields]
    sections = [section(item) for item in data["items"]]
    for i, item in enumerate(data["items"], 1):
        passport.append((f"Опыт {i} · вывод v{item['conclusion'][0]}",
                         item["plan"]["project"] + " · " + item["receipt"]["sources"][0]["sha256"]))
    title = fields[FIELDS[0]]
    paragraphs = [(True, title)]
    body = [f"<h1>{escape(title)}</h1>", conclusion.table(("Паспорт", "Исследование"), passport)]
    paragraphs.extend((False, f"{k} · {v}") for k, v in passport)
    for i, (details, headers, rows, baseline) in enumerate(sections, 1):
        heading = f"Опыт {i} · {details[0][1]}"
        body.append(f'<h2>{escape(heading)}</h2><a href="#rows{i}">К исходным строкам</a>')
        body.append(conclusion.table(("Поле", "Содержание"), details))
        paragraphs.append((True, heading))
        paragraphs.extend((False, f"{k} · {v}") for k, v in details)
        body.append(f'<h3 id="rows{i}">Измерения</h3>')
        displayed = [tuple("Пропуск" if j == 1 and v is None else v for j, v in enumerate(row)) for row in rows]
        body.append(conclusion.table(headers, displayed))
        scale = max((abs(r[1]) for r in rows if type(r[1]) in (int, float)), default=0) or 1
        for row in displayed:
            paragraphs.append((False, " · ".join(f"{h} {v}" for h, v in zip(headers, row) if v is not None)))
            if type(row[1]) in (float, int):
                bar = "█" * round(20 * (abs(row[1])/scale))
                line = f"{row[0]} · {row[1]} {row[3]}  {bar}"
                body.append(f"<p>{escape(line)}</p>")
                paragraphs.append((False, line))
        body.append("<small>Полосы показывают модуль значения.</small>")
        paragraphs.append((False, "Полосы показывают модуль значения."))
    page = f"""<!doctype html><html lang="ru"><meta charset="utf-8"><title>{escape(title)}</title>
    <style>body{{margin:2em auto;padding:0 2%;max-width:85em;font:16px/1.45 'Segoe UI',sans-serif;color:#163f38}}
    table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:.45em;border:1px solid #b8d5ca;
    overflow-wrap:anywhere;white-space:pre-wrap}}th{{background:#e2eee7}}
    button{{background:#126353;color:white;border:0;padding:1em;cursor:pointer}}</style><body id="{uid}">"""
    page += research_office.buttons(passport, sections, paragraphs) + "".join(body)
    return package(data, page)


def validate(data):
    fields = data["fields"]
    if (data["kind"] != "research" or data["version"] != PROFILE or not is_uuid7(data["id"])
            or data["previous"] == data["id"] or (data["previous"] is not None and not is_uuid7(data["previous"]))
            or set(fields) not in (set(FIELDS), set(FIELDS + APPLICATION))
            or any(not isinstance(s, str) or not s.strip() for s in fields.values()) or not data["items"]):
        raise ValueError("Проверьте паспорт выпуска, заполните поля и выберите опыты.")
    datetime.fromisoformat(data["recorded"])
    seen = set()
    for item in data["items"]:
        doc, plan = item["receipt"], item["plan"]
        uid = doc["result:order"]["id"].removeprefix("urn:uuid:")
        odses_transfer.validate(uid, plan)
        content = b64decode(item["workbook"], validate=True)
        with closing(load_workbook(BytesIO(content))) as book:
            facts, rows = exchange.verify(book, uid, plan)
        reviews = {}
        for r in doc["observations"]:
            key = r["result:row"]["id"].removeprefix("urn:uuid:")
            if key in seen:
                raise ValueError("Выберите одну согласованную версию каждой строки.")
            seen.add(key)
            for n, review in enumerate(r["result:reviews"], 1):
                if (review["result:version"] != n or review["result:status"] not in odses_review.STATUSES
                        or review["result:outcome"] not in odses_review.OUTCOMES
                        or not review["reason"].strip() or not review["author"].strip()):
                    raise ValueError("Проверьте редакции решений эксперта.")
                datetime.fromisoformat(review["recordedAt"])
            reviews[key] = r["result:reviews"]
        expected = odses_receipt.document(uid, plan, pair.digest(content), doc["recordedAt"], facts, rows, reviews)
        version, outcome, reason, author, stamp, base, statement = item["conclusion"]
        datetime.fromisoformat(stamp)
        if (portable_html.json_bytes(expected) != portable_html.json_bytes(doc)
                or type(version) is not int or version < 1 or outcome not in conclusion.choices(plan)
                or not reason.strip() or not author.strip() or not item["filename"].strip()
                or statement != (conclusion.compare(conclusion.comparison_rows(doc), base)[1] if base else None)):
            raise ValueError("Показания, сравнение или вывод расходятся с составом выпуска.")


def unpack(raw):
    try:
        data = portable_html.read_package(raw)["lab:transfer"]
        validate(data)
        expected = render(data)
        if expected != raw:
            page = raw.rpartition(portable_html.MARK)[0]
            local = expected.rpartition(portable_html.MARK)[0]
            if (research_office.comparable(local) != research_office.comparable(page)
                    or package(data, page.decode()) != raw):
                raise ValueError("Представления выпуска расходятся. Сохраните исходник для разбора.")
        return data
    except (TypeError, KeyError, IndexError, AttributeError) as exc:
        raise ValueError("Повреждён состав исследования.") from exc


def store(db, data, raw):
    digest = pair.digest(raw)
    known = db.execute("SELECT digest FROM research_release WHERE id=?", (data["id"],)).fetchone()
    if known:
        if known[0] != digest:
            raise ValueError("Идентификатор выпуска занят другой редакцией.")
        return False
    db.execute("INSERT INTO research_release VALUES (?,?,?,?,?,?,?)",
               (data["id"], data["previous"], data["recorded"], data["fields"][FIELDS[0]],
                data["fields"][FIELDS[1]], digest, raw))
    return True


def accept(path, raw):
    data = unpack(raw)
    with closing(pair.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        return store(db, data, raw)


def archive(db, uid):
    row = db.execute("SELECT html,digest FROM research_release WHERE id=?", (uid,)).fetchone()
    if not row or pair.digest(row[0]) != row[1]:
        raise ValueError("Выпуск не найден или нарушена целостность архива.")
    return row[0], unpack(row[0])


def prepare(db, path, fields, selected, previous):
    data = dict(kind="research", version=PROFILE, id=pair.uuid7(), previous=previous,
                recorded=datetime.now(timezone.utc).isoformat(), fields=fields, items=[])
    if previous and not db.execute("SELECT 1 FROM research_release WHERE id=?", (previous,)).fetchone():
        raise ValueError("Не найден предыдущий выпуск.")
    for digest, version in selected:
        row = db.execute("""SELECT version,outcome,explanation,author,recorded,baseline,statement
            FROM odses_conclusion LEFT JOIN odses_comparison USING(receipt,version,recorded)
            WHERE receipt=? ORDER BY version DESC LIMIT 1""", (digest,)).fetchone()
        if not row or row[0] != version:
            raise ValueError("Вывод изменился. Откройте список заново.")
        plan, name = conclusion.source(db, digest)
        uid, content = db.execute("SELECT order_id,workbook FROM odses_receipt WHERE digest=?", (digest,)).fetchone()
        root = plan.get("assignment", {}).get("root", uid)
        state = odses_team.state(db, root)
        for key, *_ in exchange.plan_rows(uid, plan):
            item = state[key]
            if not any(r["receipt"] == digest for r in item["versions"].get(item["selected"], [])):
                raise ValueError("Сверьте конкурирующие результаты и выберите согласованную книгу.")
        data["items"].append(dict(plan=plan, filename=name, receipt=odses_receipt.export(path, digest),
                                  conclusion=row, workbook=b64encode(content).decode()))
    validate(data)
    return data


def revision_token(data):
    return pair.digest(portable_html.json_bytes([data["previous"], data["fields"], data["items"]]))


def publish(path, fields, selected, previous=None, *, reviewed=None):
    with closing(pair.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        data = prepare(db, path, fields, selected, previous)
        if reviewed is not None and revision_token(data) != reviewed:
            raise ValueError("После просмотра данные изменились. Проверьте проект ещё раз.")
        raw = render(data)
        store(db, data, raw)
    return data["id"], raw
