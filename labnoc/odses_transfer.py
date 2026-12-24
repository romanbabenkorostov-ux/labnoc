"""Перенос задания или возврата внутри проверяемого пакета labnoc.html/1."""
from base64 import b64decode, b64encode
from contextlib import closing
from datetime import datetime
from html import escape
from io import BytesIO
import json
from uuid import UUID, uuid5

from openpyxl import load_workbook

from . import equipment, odses_exchange as exchange, odses_team as team, portable_html, workspace_pair as pair
from .odses_conclusion import table


def export(path, digest):
    with closing(pair.connect(path, True)) as db:
        uid, issued, data, name = db.execute("""SELECT o.id,o.issued,r.workbook,r.filename FROM odses_receipt r
            JOIN odses_order o ON o.id=r.order_id WHERE r.digest=?""", (digest,)).fetchone()
        plan = team.order(db, uid)
    if pair.digest(data) != digest:
        raise ValueError("Повреждена книга возврата.")
    title = "Возврат · " + plan["project"]
    body = ['<!doctype html><html lang="ru"><meta charset="utf-8">',
            '<style>body{font:16px sans-serif;max-width:65em;margin:2em auto;color:#16434a}'
            'th,td{padding:.45em;border-bottom:1px solid #ccc;text-align:left;white-space:pre-wrap}</style>',
            f'<title>{escape(title)}</title><body><h1>{escape(title)}</h1>',
            f'<p>Задание {escape(uid)}</p>']
    with closing(load_workbook(BytesIO(data))) as book:
        for sheet in exchange.SHEETS:
            rows = iter(book[sheet].values)
            body.extend([f"<h2>{sheet}</h2>", table([escape(str(v or "")) for v in next(rows)], rows)])
    body.append("</body></html>")
    checksum = pair.digest(data)
    source = {"type": "SourceFile", "id": "urn:sha256:" + checksum, "filename": name, "sha256": checksum}
    transfer = dict(version=1, order=uid, issued=issued, plan=plan, kind="return",
                    workbook=b64encode(data).decode("ascii"))
    return portable_html.pack("".join(body), digest + ".html", title, [source], [], transfer=transfer)


def validate(uid, plan):
    UUID(uid)
    UUID(plan["search_id"])
    allowed = {*exchange.FIELDS, "plots", "parallels", "search_id", "equipment", "assignment", "matrix", "selection"}
    if set(plan) - allowed or any(
            not isinstance(plan[k], str) or len(plan[k]) > 32767
            or (not plan[k].strip() and k not in ("control", "hypothesis", "questions"))
            for k in exchange.FIELDS):
        raise ValueError("Недопустимые поля задания.")
    for row in plan.get("equipment", []):
        if len(row) != len(equipment.HEADERS) or any(
                not isinstance(row[i], str) for i in (3, 4, 5, 6, 12, 13, 16)):
            raise ValueError("Проверьте описание оборудования.")
    for field in ("environment", "variants"):
        lines = plan[field].splitlines()
        if any(not s.strip() for s in lines) or len(set(lines)) != len(lines):
            raise ValueError("Пустые или повторяющиеся строки плана.")
    for k in ("plots", "parallels"):
        if type(plan[k]) is not int or plan[k] < 1:
            raise ValueError("Проверьте количество повторностей.")
    if len(plan["variants"].splitlines()) * plan["plots"] * plan["parallels"] > 1048575:
        raise ValueError("Проверьте размер задания.")
    if "matrix" in plan or "selection" in plan:
        from .odses_matrix import validate
        validate(plan)
    if "assignment" in plan:
        part = plan["assignment"]
        team.participant(plan["executor"], part["person"])
        if (not part["role"].strip() or uid == part["root"] or not part["rows"]
                or len({r[0] for r in part["rows"]}) != len(part["rows"])):
            raise ValueError("Некорректное назначение.")
        UUID(part["root"])
        for key, variant, plot, sample, parallel in part["rows"]:
            UUID(key)
            if (variant not in plan["variants"].splitlines() or not isinstance(sample, str)
                    or type(plot) is not int or type(parallel) is not int
                    or not 1 <= plot <= plan["plots"] or not 1 <= parallel <= plan["parallels"]):
                raise ValueError("Проверьте строки подзадания.")


def unpack(raw):
    try:
        doc = portable_html.read_package(raw)
        if "lab:transfer" not in doc:
            raise ValueError("Выберите HTML для переноса задания или возврата.")
        data = doc["lab:transfer"]
        if data["version"] != 1 or data["kind"] not in ("order", "return"):
            raise ValueError("Неизвестная версия переноса.")
        uid, plan = data["order"], data["plan"]
        validate(uid, plan)
        datetime.fromisoformat(data["issued"])
        content = b64decode(data["workbook"], validate=True)
        source, = doc["sources"]
        if (pair.digest(content) != source["sha256"] or source["id"] != "urn:sha256:" + source["sha256"]
                or not isinstance(source["filename"], str)):
            raise ValueError("Книга не соответствует паспорту.")
        with closing(load_workbook(BytesIO(content))) as book:
            if data["kind"] == "return":
                actual, rows = exchange.verify(book, uid, plan)
            else:
                for title, expected in exchange.layout(uid, plan).items():
                    sheet = book[title]
                    width = sheet.max_column
                    if (sheet.max_row != len(expected) or width != max(map(len, expected))
                            or any(row != tuple(r + [None]*(width-len(r)))
                                   for row, r in zip(sheet.values, expected))):
                        raise ValueError("Пустой бланк расходится с планом.")
                if set(book.sheetnames) != set(exchange.SHEETS):
                    raise ValueError("Проверьте листы задания.")
                actual, rows = None, []
        return data, source["filename"], content, actual, rows
    except (AttributeError, TypeError, KeyError, IndexError) as exc:
        raise ValueError("Повреждена структура пакета переноса.") from exc


def accept(path, source, expected_digest):
    raw = source.read_bytes()
    if pair.digest(raw) != expected_digest:
        raise ValueError("HTML изменился после проверки.")
    data, filename, content, actual, rows = unpack(raw)
    uid, plan = data["order"], data["plan"]
    with closing(pair.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        known = db.execute("SELECT plan FROM odses_order WHERE id=?", (uid,)).fetchone()
        if known:
            if json.loads(known[0]) != plan:
                raise ValueError("С этим идентификатором сохранён другой план.")
        else:
            if "assignment" not in plan:
                from .odses_matrix import check_new
                check_new(db, plan, uid)
            if "assignment" in plan:
                part = plan["assignment"]
                team.identify(db, plan["executor"], part["person"])
                if db.execute("SELECT 1 FROM odses_order WHERE id=?", (part["root"],)).fetchone():
                    team.check_assignment(part["root"], team.order(db, part["root"]), plan)
            for child, in db.execute("SELECT plan FROM odses_order WHERE json_extract(plan,'$.assignment.root')=?", (uid,)):
                team.check_assignment(uid, plan, json.loads(child))
            # Не переносим чужую историю поиска и не подменяем её местной.
            ref = str(uuid5(UUID(uid), "transfer"))
            db.execute("INSERT INTO observation_search VALUES (?,?,NULL,?,?)",
                       (ref, data["issued"], "{}", pair.dumps(dict(scope="transfer", order=uid))))
            db.execute("INSERT INTO odses_order VALUES (?,?,?,?,?)",
                       (uid, ref, data["issued"], pair.dumps(plan), exchange.workbook(uid, plan)))
        if rows:
            return exchange.store_return(db, uid, filename, content, actual, rows, original=raw)
    return uid
