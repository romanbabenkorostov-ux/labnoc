"""Вывод по целой квитанции ODSES и автономный отчёт исследователя."""
from contextlib import closing
from datetime import datetime, timezone
from html import escape
import json

from . import odses_receipt, workspace_pair as pair
from .conclusion import OUTCOMES
from .portable_html import pack


def choices(plan):
    return OUTCOMES if plan["hypothesis"].strip() else ("поисковый опыт",)


def source(db, digest):
    row = db.execute("""SELECT o.plan,r.filename FROM odses_receipt r
        JOIN odses_order o ON o.id=r.order_id WHERE r.digest=?""", (digest,)).fetchone()
    if not row:
        raise ValueError("Квитанция не найдена в рабочей базе.")
    return json.loads(row[0]), row[1]


def register(path, digest, version, outcome, explanation, author):
    with closing(pair.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        plan, _ = source(db, digest)
        if outcome not in choices(plan) or not explanation.strip() or not author.strip():
            raise ValueError("Укажите вывод, обоснование и автора.")
        current, = db.execute("SELECT coalesce(max(version),0) FROM odses_conclusion WHERE receipt=?",
                              (digest,)).fetchone()
        if version != current:
            raise ValueError("Вывод уже изменён. Откройте квитанцию заново и проверьте новую версию.")
        db.execute("INSERT INTO odses_conclusion VALUES (?,?,?,?,?,?)",
                   (digest, current + 1, outcome, explanation.strip(), author.strip(),
                    datetime.now(timezone.utc).isoformat()))


def table(headings, rows):
    header = "".join(f"<th>{label}</th>" for label in headings)
    body = []
    for row in rows:
        cells = "".join(f"<td>{escape(str(value)) if value is not None else '—'}</td>" for value in row)
        body.append(f"<tr>{cells}</tr>")
    return f"<table><thead><tr>{header}</tr></thead><tbody>{''.join(body)}</tbody></table>"


def report(path, digest):
    receipt = odses_receipt.export(path, digest)
    with closing(pair.connect(path, True)) as db:
        plan, filename = source(db, digest)
        conclusions = db.execute("""SELECT version,outcome,explanation,author,recorded
            FROM odses_conclusion WHERE receipt=? ORDER BY version DESC""", (digest,)).fetchall()
    title = "Опыт · " + plan["project"]
    parts = [f"<h1>{escape(title)}</h1>", f"<p><b>Цель</b> · {escape(plan['goal'])}</p>",
             f"<p><b>Гипотеза</b> · {escape(plan['hypothesis'] or 'Не задана, поисковый опыт')}</p>"]
    if conclusions:
        parts.append("<h2>Вывод исследователя</h2>")
        for version, outcome, explanation, author, recorded in conclusions:
            if version != conclusions[0][0]:
                parts.append("<h3>Предыдущая версия</h3>")
            parts.append(f"<p><b>Версия {version} · {escape(outcome)}</b><br>{escape(explanation)}"
                         f"<br>{escape(author)} · {escape(recorded)}</p>")
    parts.extend([f"<p><b>Показатель</b> · {escape(plan['indicator'])}, {escape(plan['unit'])}<br>"
                  f"<b>Методика</b> · {escape(plan['method'])}<br>"
                  f"<b>Факторы</b> · {escape(plan['axes'])}</p>",
                  table(("Условия по плану", "Факт", "Пояснение"),
                        ((c["environment"], c["result:actual"], c["reason"]) for c in receipt["result:conditions"])),
                  "<h2>Результаты всей книги</h2>"])
    rows = []
    for entry in receipt["observations"]:
        loc = entry["locations"][0]
        rows.append((entry["result:variant"], entry["result:plot"], entry["result:sample"],
                     entry["result:parallel"], "Пропуск" if entry["value"] is None else entry["value"],
                     entry.get("reason"), loc["sheet"] + "!" + loc["cell"]))
    parts.append(table(("Вариант", "Делянка", "Проба", "Параллель", "Значение", "Комментарий", "Источник"), rows))
    parts.append(f"<p>Задание · {escape(receipt['result:order']['id'])}<br>Книга · {escape(filename)}"
                 f"<br>Квитанция SHA-256 · {escape(digest)}</p>")
    page = """<!doctype html><html lang="ru"><meta charset="utf-8"><style>
    body{font:16px 'Segoe UI',sans-serif;color:#193e34;max-width:70em;margin:2em auto;padding:0 1em}
    h1,h2{color:#105848}table{border-collapse:collapse;width:100%}th{background:#e2eee7}
    th,td{padding:6px;border:1px solid #bbcec5;text-align:left}td,p{white-space:pre-wrap;overflow-wrap:anywhere}
    </style>""" + f"<title>{escape(title)}</title><body>" + "".join(parts)
    version = conclusions[0][0] if conclusions else 0
    return page, version, choices(plan), title, dict(receipt["sources"][0], filename=filename)


def save(target, snapshot):
    page, version, _, title, source_file = snapshot
    if not version:
        raise ValueError("Сначала запишите вывод.")
    data = pack(page, target.name, title, [source_file], [])
    try:
        with target.open("xb") as stream:
            stream.write(data)
    except FileExistsError as exc:
        raise ValueError("Файл уже существует. Выберите другое имя.") from exc
