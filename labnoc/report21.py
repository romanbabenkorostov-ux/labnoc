"""Выпуск адресных карточек таблиц 2.1.8–2.1.17 из сверенного отчёта 2025 года."""
import argparse
from collections import Counter
from contextlib import closing
from html import escape
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from openpyxl import Workbook

from .elementary import source
from .experiment_identity import ensure
from .portable_html import pack, read_package, register_html, sha, uri
from .report_index import WORD, text
from .workspace_pair import connect

REGISTRY = Path(__file__).resolve().parents[1] / "spec/report-2025-section-2-1.json"
TITLE = "ЛабНОЦ 2025 · Раздел 2.1 · ПАУ, металлы и морфометрия"
ALIAS = "case-report-2025-section-21.html"
EXPECTED = {295: 180, 320: 180, 348: 180, 364: 90, 380: 84, 384: 176,
            386: 112, 409: 72, 412: 12, 594: 24, 606: 30, 615: 24}
QUESTIONS = {
    295: "Какая единица использована для отдельных ПАУ? В тексте блока 286 суммы приведены в нг/г.",
    320: "Подтвердите единицу для отдельных ПАУ. В блоке 306 суммы приведены в нг/г.",
    348: "Какие исходные пробы, формула и правило округления использованы для коэффициента?",
    364: "По каким строкам и с какими параметрами рассчитана регрессия?",
    409: "В каких единицах и на какую массу пересчитано содержание металла?",
    606: "Подтвердите единицы столбцов 5–6 и расшифровку ЦЦ.",
    615: "Уточните единицу толщины листовой пластинки. В столбце 5 указано мкм².",
}


def grid(table):
    for row in table.findall(WORD + "tr"):
        cells = []
        for cell in row.findall(WORD + "tc"):
            span = cell.find(WORD + "tcPr/" + WORD + "gridSpan")
            width = int(span.get(WORD + "val")) if span is not None else 1
            cells.append((text(cell), width))
        yield cells


def verified_rows(block, body):
    number = block["body_block"]
    original = list(grid(body[number - 1]))
    rows = []
    for header in block.get("header_rows", []):
        rows.append([(v, 1) for v in header])
    for row in block["rows"]:
        if row["row"] != len(rows) + 1:
            raise ValueError(f"Разрыв нумерации в блоке {number}")
        if "cells" not in row:
            rows.append([(row["group"], 16)])
            continue
        cells = []
        column = 1
        for cell in row["cells"]:
            if isinstance(cell, str):
                cells.append((cell, 1))
            else:
                if cell["column"] != column:
                    raise ValueError(f"Смещение сетки в блоке {number}")
                cells.append((cell["text"], cell.get("span", 1)))
            column += cells[-1][1]
        rows.append(cells)
    # В 2.1.9 последняя ячейка занимает две позиции сетки, но содержит одно значение.
    if number == 320:
        for cells in original:
            if len(cells) == 16 and cells[-1][1] == 2:
                cells[-1] = (cells[-1][0], 1)
    if rows != original:
        raise ValueError(f"Текст или объединения блока {number} отличаются от DOCX")
    return [[value for value, width in row for _ in range(width)] for row in rows]


def entries(block, rows):
    # Индексы строк и столбцов в адресах начинаются с единицы.
    group = variant = ""
    for n, row in enumerate(rows, 1):
        if n == 1:
            continue
        role = "publication"
        first = 2
        headings = rows[0]
        if block in (295, 320, 348):
            if n in (2, 9):
                group = row[0]
                continue
            if block == 348:
                role = "coefficient"
        elif block == 364:
            if n == 2:
                continue
            role = "regression"
            headings = [f"{b} · {a}" for a, b in zip(rows[0], rows[1], strict=True)]
        elif block in (380, 409):
            first = 3
            group = row[1]
            if block == 380 and n >= 14:
                role = "reference"
        elif block in (384, 386):
            if n == 2 or not row[0]:
                continue
            if len(set(row)) == 1:
                group = row[0]
                continue
            media = rows[2 if block == 384 else 3]
            headings = [f"{a} · {b}" for a, b in zip(rows[1], media, strict=True)]
        elif block == 412:
            role = "reference"
        elif block in (594, 606):
            if n == 2:
                continue
            headings = [" · ".join(filter(None, (a, b))) for a, b in zip(rows[0], rows[1], strict=True)]
        variant = row[0] or variant
        for col in range(first, len(row) + 1):
            indicator = headings[col - 1]
            if block in (380, 384, 386):
                indicator += ", мг/кг"
            notes = []
            if role == "publication":
                notes.append("Где находятся ведомость измерений и идентификаторы проб?")
            if block in QUESTIONS:
                notes.append(QUESTIONS[block])
            if "НБ" in variant:
                notes.append("Совпадает ли НБ с НС из таблицы 2.1.2?")
            if variant.endswith("+ П"):
                notes.append("Обозначает ли П перекись водорода?")
            if "±" in row[col - 1]:
                notes.append("Как определена величина после ± и сколько независимых повторностей учтено?")
            yield n, col, role, variant, group, indicator, row[col - 1], " ".join(notes)


KINDS = {"publication": "Опубликованное значение", "reference": "Справочные данные",
         "coefficient": "Производный коэффициент", "regression": "Параметр регрессии"}


def extract(report):
    registry = json.loads(REGISTRY.read_text("utf8"))
    if source(report)["sha256"] != registry["sha256"]:
        raise ValueError("Для этой редакции отчёта требуется повторная сверка")
    with ZipFile(report) as archive:
        body = ET.fromstring(archive.read("word/document.xml")).find(WORD + "body")
    for table in registry["tables"]:
        for block in table.get("blocks", []):
            index = block["body_block"]
            if index in EXPECTED:
                for record in entries(index, verified_rows(block, body)):
                    yield table, index, record


def publish(database, report, directory):
    records = list(extract(report))
    if Counter(index for _, index, _ in records) != EXPECTED:
        raise ValueError("Изменилось количество адресованных ячеек")
    sources = [source(report)]
    members = []
    links = {}
    directory.parent.mkdir(parents=True, exist_ok=True)
    if directory.exists():
        raise FileExistsError("Для выпуска укажите новый каталог редакции")
    with closing(connect(database)) as db, db, closing(Workbook()) as book:
        db.execute("BEGIN IMMEDIATE")
        sheet = book.active
        sheet.title = "Раздел 2.1"
        sheet.append(("Таблица", "Блок", "Строка", "Столбец", "Вид", "Вариант или ПАУ",
                      "Группа", "Показатель", "Исходная запись", "Вопрос автору", "UUID", "SHA-256 DOCX"))
        for table, block, record in records:
            n, col, role, variant, group, indicator, value, note = record
            number = table["number"]
            alias = f"report25-b{block}-r{n}-c{col}.html"
            uid = ensure(db, alias)
            kind = KINDS[role]
            sheet.append((number, block, n, col, kind, variant, group, indicator, value, note, uid,
                          sources[0]["sha256"]))
            where = f"Таблица {number} · блок {block} · строка {n} · столбец {col}"
            condition = " · ".join(filter(None, (variant, group)))
            title = f"{number} · {condition} · {indicator}"
            body = ('<!doctype html><html lang="ru"><meta charset="utf-8"><body>'
                    f'<h1>{escape(title)}</h1><p>{escape(table["caption"])}</p>'
                    f'<table><tr><th>Вид</th><th>Запись Word</th><th>Адрес</th></tr>'
                    f'<tr><td>{kind}</td><td>{escape(value)}</td><td>{where}</td></tr></table>'
                    f'<p>{escape(report.name)} · SHA-256 {sources[0]["sha256"]}</p>')
            if note:
                body += f"<h2>Вопрос автору</h2><p>{escape(note)}</p>"
            observation = {"lab:address": where, "lab:value": value, "lab:role": role}
            card = pack(body, alias, title, sources, [], elementary={
                "lab:condition": condition, "lab:indicator": indicator, "lab:observations": [observation]})
            digest = sha(card)
            members.append({"filename": uid + ".html", "sha256": digest, "lab:kind": "card",
                            "lab:cardId": read_package(card)["id"]})
            links.setdefault(table["caption"], []).append(f'<li><a download="{uid}.html" data-member="{digest}" '
                         f'href="{uri(card, "text/html")}">{escape(title)}</a> · {escape(value)} · {kind}</li>')
        sheet.freeze_panes = "E2"
        sheet.auto_filter.ref = sheet.dimensions
        for col, width in zip("ABCDEFGHIJKL", (13, 10, 10, 11, 30, 33, 18, 54, 25, 75, 40, 68)):
            sheet.column_dimensions[col].width = width
        name = ensure(db, ALIAS)
        page = directory / (name + ".html")
        body = ('<!doctype html><html lang="ru"><meta charset="utf-8"><body>'
                f'<h1>{TITLE}</h1><p>Выберите строку, чтобы сохранить карточку с адресом в отчёте.</p>'
                + "".join(f"<details><summary>{escape(caption)} ({len(items)})</summary><ul>"
                          + "".join(items) + "</ul></details>" for caption, items in links.items()))
        data = pack(body, ALIAS, TITLE, sources, [], members)
        with TemporaryDirectory(dir=directory.parent) as tmp:
            stage = Path(tmp) / "edition"
            stage.mkdir()
            (stage / page.name).write_bytes(data)
            book.save(stage / page.with_suffix(".xlsx").name)
            stage.rename(directory)
    register_html(database, page)
    return page


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "report", "directory"):
        parser.add_argument(key, type=Path)
    print(publish(**vars(parser.parse_args())))
