"""Вывод по целой квитанции ODSES и автономный отчёт исследователя."""
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
from html import escape
import json
from typing import NamedTuple

from . import odses_receipt, odses_review, workspace_pair as pair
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


class Report(NamedTuple):
    page: str
    version: int
    outcomes: tuple
    title: str
    source_file: dict
    options: dict
    baseline: str


def comparison_rows(receipt):
    rows = receipt["observations"]
    if (len(rows) != 2 or rows[0]["result:variant"] == rows[1]["result:variant"]
            or any(r["result:kind"] != "numeric" for r in rows)):
        return {}
    return {r["result:row"]["id"]: r for r in rows}


def number(value):
    return format(value, "f").replace(".", ",")


def compare(rows, baseline):
    if baseline not in rows:
        raise ValueError("Для сравнения нужны два варианта с одним числом на каждый.")
    base = rows[baseline]
    subject, = (key for key in rows if key != baseline)
    row = rows[subject]
    x, b = (Decimal(str(r["value"])) for r in (row, base))
    diff = x - b
    unit = row["unit"]
    text = (f'Для варианта «{row["result:variant"]}» значение показателя «{row["indicator"]}» '
            f'составило {number(x)} {unit}. База «{base["result:variant"]}» — {number(b)} {unit}. ')
    if not diff:
        text += "Значения совпадают."
    else:
        direction = "выше" if diff > 0 else "ниже"
        text += f"Значение {direction} на {number(abs(diff))} {unit}."
    if b > 0 and diff:
        percent = abs(diff) * 100 / b
        magnitude = "менее 0,1" if percent < Decimal("0.1") else f"{percent:.1f}".replace(".", ",")
        text += f" Относительное различие — {magnitude} %."
    elif not b:
        text += "При нулевой базе процент не определён."
    elif b < 0:
        text += "Для отрицательной базы показана только абсолютная разность."
    return subject, text


def comparison_html(rows, baseline, statement):
    values = sorted(rows.items(), key=lambda item: item[0] != baseline)
    scale = max(abs(r["value"]) for _, r in values) or 1
    lines = []
    for key, row in values:
        value = row["value"]
        label = escape(row["result:variant"])
        status = odses_review.STATUSES.get(row.get("result:status"), "Не проверено")
        if row["result:outcome"] == "rejected":
            status += " · отклонено экспертом"
        color = "#52677b" if key == baseline else "#007466"
        bar = "█" * round(24 * (abs(value) / scale))
        lines.append(f'{label} · {number(Decimal(str(value)))} <span style="color:{color}">{bar}</span> · {status}')
    return (f'<p>{escape(statement)}</p><p>{"<br>".join(lines)}</p>'
            '<p>Длина полосы показывает модуль значения. Разность = вариант − база. '
            'Для положительной базы процент = |разность| × 100 / база. '
            '<a href="#sources">К исходным строкам</a></p>')


def register(path, digest, version, outcome, explanation, author, *, baseline=""):
    if baseline:
        rows = comparison_rows(odses_receipt.export(path, digest))
        subject, statement = compare(rows, baseline)
    with closing(pair.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        plan, _ = source(db, digest)
        if outcome not in choices(plan) or not explanation.strip() or not author.strip():
            raise ValueError("Укажите вывод, обоснование и автора.")
        current, = db.execute("SELECT coalesce(max(version),0) FROM odses_conclusion WHERE receipt=?",
                              (digest,)).fetchone()
        if version != current:
            raise ValueError("Вывод уже изменён. Откройте квитанцию заново и проверьте новую версию.")
        stamp = datetime.now(timezone.utc).isoformat()
        db.execute("INSERT INTO odses_conclusion VALUES (?,?,?,?,?,?)",
                   (digest, current + 1, outcome, explanation.strip(), author.strip(), stamp))
        if baseline:
            db.execute("INSERT INTO odses_comparison VALUES (?,?,?,?,?,?)",
                       (digest, current + 1, stamp, baseline, subject, statement))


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
        conclusions = db.execute("""SELECT version,outcome,explanation,author,recorded,baseline,statement
            FROM odses_conclusion LEFT JOIN odses_comparison USING(receipt,version,recorded)
            WHERE receipt=? ORDER BY version DESC""", (digest,)).fetchall()
    title = "Опыт · " + plan["project"]
    parts = [f"<h1>{escape(title)}</h1>", f"<p><b>Цель</b> · {escape(plan['goal'])}</p>",
             f"<p><b>Гипотеза</b> · {escape(plan['hypothesis'] or 'Не задана, поисковый опыт')}</p>"]
    options = comparison_rows(receipt)
    if conclusions:
        parts.append("<h2>Вывод исследователя</h2>")
        for version, outcome, explanation, author, recorded, baseline, statement in conclusions:
            parts.append(f"<h3>Версия {version} · {escape(outcome)}</h3>")
            if baseline:
                parts.append(comparison_html(options, baseline, statement))
            parts.append(f"<p>{escape(explanation)}"
                         f"<br>{escape(author)} · {escape(recorded)}</p>")
    parts.extend([f"<p><b>Показатель</b> · {escape(plan['indicator'])}, {escape(plan['unit'])}<br>"
                  f"<b>Методика</b> · {escape(plan['method'])}<br>"
                  f"<b>Факторы</b> · {escape(plan['axes'])}</p>",
                  table(("Условия по плану", "Факт", "Пояснение"),
                        ((c["environment"], c["result:actual"], c["reason"]) for c in receipt["result:conditions"])),
                  '<h2><a name="sources" id="sources"></a>Результаты всей книги</h2>'])
    rows = []
    for entry in receipt["observations"]:
        loc = entry["locations"][0]
        rows.append((entry["result:variant"], entry["result:plot"], entry["result:sample"],
                     entry["result:parallel"], "Пропуск" if entry["value"] is None else entry["value"],
                     entry.get("reason"), loc["sheet"] + "!" + loc["cell"],
                     odses_review.STATUSES.get(entry.get("result:status"), "Не проверено")))
    parts.append(table(("Вариант", "Делянка", "Проба", "Параллель", "Значение", "Комментарий", "Источник", "Оценка строки"), rows))
    if "matrix" in plan:
        from .odses_matrix import phrase
        parts.append(f"<h2>Срок по плану · {escape(plan['matrix']['term'])}</h2>")
        for entry in receipt["observations"]:
            if entry["result:kind"] == "numeric":
                text = phrase(plan, entry["result:variant"], entry["value"])
                parts.append(f"<p>{escape(entry['locations'][0]['cell'])} · {escape(text)}</p>")
    parts.append(f"<p>Задание · {escape(receipt['result:order']['id'])}<br>Книга · {escape(filename)}"
                 f"<br>Квитанция SHA-256 · {escape(digest)}</p>")
    page = """<!doctype html><html lang="ru"><meta charset="utf-8"><style>
    body{font:16px 'Segoe UI',sans-serif;color:#193e34;max-width:70em;margin:2em auto;padding:0 1em}
    h1,h2{color:#105848}table{border-collapse:collapse;width:100%}th{background:#e2eee7}
    th,td{padding:6px;border:1px solid #bbcec5;text-align:left}td,p{white-space:pre-wrap;overflow-wrap:anywhere}
    </style>""" + f"<title>{escape(title)}</title><body>" + "".join(parts)
    version = conclusions[0][0] if conclusions else 0
    baseline = conclusions[0][5] if conclusions else next(
        (key for key, row in options.items() if row["result:variant"] == plan["control"]), "")
    return Report(page, version, choices(plan), title, dict(receipt["sources"][0], filename=filename),
                  options, baseline or "")


def save(target, snapshot):
    if not snapshot.version:
        raise ValueError("Сначала запишите вывод.")
    data = pack(snapshot.page, target.name, snapshot.title, [snapshot.source_file], [])
    try:
        with target.open("xb") as stream:
            stream.write(data)
    except FileExistsError as exc:
        raise ValueError("Файл уже существует. Выберите другое имя.") from exc
