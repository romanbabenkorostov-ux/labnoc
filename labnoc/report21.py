"""Выпуск адресных карточек таблиц 2.1.1–2.1.17 из сверенного отчёта 2025 года."""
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
TITLE = "ЛабНОЦ 2025 · Раздел 2.1 · Среда, дизайн, методики и результаты"
ALIAS = "case-report-2025-section-21.html"
EXPECTED = {84: 12, 91: 6, 165: 18, 175: 16, 200: 20, 250: 75, 269: 50, 272: 25,
            295: 180, 320: 180, 348: 180, 364: 90, 380: 84, 384: 176,
            386: 112, 409: 72, 412: 12, 594: 24, 606: 30, 615: 24}
QUESTIONS = {
    175: "Укажите единицы измерения и расшифровку структурных параметров образца.",
    295: "Какая единица измерения использована для отдельных ПАУ? В тексте блока 286 суммы приведены в нг/г.",
    320: "Подтвердите единицу измерения для отдельных ПАУ. В блоке 306 суммы приведены в нг/г.",
    348: "Какие исходные пробы, формула и правило округления использованы для коэффициента?",
    364: "По каким строкам и с какими параметрами рассчитана регрессия?",
    409: "В каких единицах измерения и на какую массу пересчитано содержание металла?",
    606: "Подтвердите единицы измерения столбцов 5–6 и расшифровку ЦЦ.",
    615: "Уточните единицу измерения толщины листовой пластинки. В столбце 5 указано мкм².",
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
            yield n, col, role, variant, group, indicator, row[col - 1], notes


KINDS = {"chart": "Точка диаграммы DOCX", "summary": "Сводное значение", "environment": "Характеристика среды", "design": "Вариант опыта",
         "image": "Запись с изображения", "material": "Параметр образца",
         "method": "Параметр методики", "publication": "Опубликованное значение", "reference": "Справочные данные",
         "coefficient": "Производный коэффициент", "regression": "Параметр регрессии"}


def early_entries(table, body, archive):
    """Сохранить текст и адреса реестра, включая расшифровки изображений."""
    number = table["number"]
    if "figures" in table:
        figure, = table["figures"]
        index = table["body_block"]
        if sha(archive.read(figure["member"])) != figure["sha256"]:
            raise ValueError(f"Изменилась иллюстрация {number}")
        for n, row in enumerate(figure["rows"], 1):
            for col, (label, value) in enumerate(zip(figure["headers"], row, strict=True), 1):
                if col == 1:
                    continue
                notes = ("Что означает столбец A и в каких единицах измерения он приведён?",) if label == "A" else ()
                yield table, index, (n, col, "image", row[0], figure["area"], label, value, notes)
        return
    if "body_block" in table:
        index = table["body_block"]
        rows = list(grid(body[index - 1]))
        for item in table.get("observations", []):
            n, col = item["row"], item["column"]
            value = item["source_literal"]
            if rows[n - 1][col - 1][0] != value or rows[n - 1][0][0] != item["sample"]:
                raise ValueError(f"Проверьте адрес {number}, строка {n}, столбец {col}")
            role = "environment" if index == 84 else "material"
            notes = (QUESTIONS[index],) if index in QUESTIONS else ()
            yield table, index, (n, col, role, item["sample"], "", item["parameter"], value, notes)
        for item in table.get("variants", []):
            n = item["row"]
            fields = [item[k] for k in ("variant", "abbreviation", "principle")]
            if [v for v, _ in rows[n - 1]] != fields:
                raise ValueError(f"Проверьте вариант {number}, строка {n}")
            yield table, index, (n, 2, "design", fields[0], fields[2], "Сокращение", fields[1], ())
        return
    header = table["blocks"][0]["header_rows"]
    labels = header[0]
    if number == "2.1.6":
        labels = [*labels[:2], *(labels[2] + " · " + s for s in header[1][2:4]), *labels[3:]]
    for block in table["blocks"]:
        index = block["body_block"]
        original = list(grid(body[index - 1]))
        for item in block["rows"]:
            n, cells = item["row"], item["cells"]
            if [v for v, _ in original[n - 1]] != [" ".join(v.split()) for v in cells]:
                raise ValueError(f"Проверьте строку {n} блока {index}")
            for col, (label, value) in enumerate(zip(labels, cells, strict=True), 1):
                if col == 1:
                    continue
                notes = []
                if label in ("LOD", "LOQ"):
                    notes.append("В каких единицах измерения и для какой матрицы заданы LOD и LOQ?")
                if value == "-":
                    notes.append("Что означает прочерк в графе температуры кипения?")
                role = "reference" if index == 250 else "method"
                yield table, index, (n, col, role, cells[0], "", label, value, notes)


def questions(records):
    if records and records[0][2][2] == "chart":
        for note in dict.fromkeys(note for _, _, row in records for note in row[-1]):
            figures = dict.fromkeys(f"{data['number']} · блок {block} · {data['Часть DOCX']}"
                                    for data, block, row in records if note in row[-1])
            coords = [(row[0], row[1]) for _, _, row in records if note in row[-1]]
            scope = "ряды 0–1 · точки 0–3" if len(coords) > 1 else f"ряд {coords[0][0]} · точка {coords[0][1]}"
            yield "2025.small", "Отчёт 2025 · " + " / ".join(figures) + " · " + scope, note
        return
    grouped = {}
    for table, block, record in records:
        n, col, *_, notes = record
        for note in notes:
            key = table["number"], block, note
            grouped.setdefault(key, {}).setdefault(n, []).append(col)
    for (number, block, note), rows in grouped.items():
        positions = "; ".join(f"{n} ({','.join(map(str, cols))})" for n, cols in rows.items())
        address = f"Отчёт 2025 · {number} · блок {block} · строки (столбцы) {positions}"
        yield "LABNOC", address, note
    if not any(block in EXPECTED for _, block, _ in records):
        return
    yield "2025.big", "Таблицы 2.1.8, 2.1.12 и Лист1 NPK", "Совпадают ли делянки и сроки отбора?"
    yield "2025.small", "Рисунок 2.3.10 · подвижный фосфор · точки 0–3", (
        "Какие строки вошли в каждую точку? Какую формулу и правило округления применили?")
    yield "1.5.4", "1.5.4 · лист ИПБС Cu разной формы и размеров", (
        "Как получены значения с длинной дробной частью? Где исходные замеры?")
    yield "1.5.4", "1.5.4 · ragged.7000.*", (
        "В описании указано missing, в поставке шесть строк planned. Какие сочетания выполнялись?")
    yield "3.3", "3.3 · Cu 7000 нм", "Предусмотрены ли нормативы для этого размера?"
    for code in ("1.1.pest", "1.2.pah", "1.2.adapt", "1.3.micro", "1.4.sorb", "1.6.synth"):
        yield code, f"Раздел 1 · {code}", "Где доступны первичные таблицы, уровни факторов и план опыта?"
    yield "LABNOC", "Отчёт 2025 · таблицы 2.1.6 и 2.1.7", (
        "Как сопоставить написания «Дибенз(a,h)антрацен» и «Дибенз(а,h)антрацен»?")


def register_questions(db, digest, records):
    batches = db.execute("SELECT DISTINCT batch FROM odses_data_file WHERE checksum_sha256=?", (digest,))
    for batch, in batches:
        experiments = dict(db.execute("SELECT code,id FROM odses_experiment WHERE batch=?", (batch,)))
        for code, address, question in questions(records):
            prefix = "report21:" if records[0][1] in EXPECTED else "report2025:"
            key = prefix + sha(json.dumps([code, address, question]).encode())
            db.execute("""INSERT INTO odses_review_question
                          (batch,id,experiment_id,entity_table,entity_id,question,addressee_role)
                          VALUES (?,?,?,'data_file',?,?,'автор')
                          ON CONFLICT(batch,id) DO NOTHING""",
                       (batch, key, experiments.get(code, experiments.get("LABNOC")), address, question))


def extract(report):
    registry = json.loads(REGISTRY.read_text("utf8"))
    if source(report)["sha256"] != registry["sha256"]:
        raise ValueError("Для этой редакции отчёта требуется повторная сверка")
    with ZipFile(report) as archive:
        body = ET.fromstring(archive.read("word/document.xml")).find(WORD + "body")
        for table in registry["tables"][:7]:
            yield from early_entries(table, body, archive)
    for table in registry["tables"][7:]:
        for block in table.get("blocks", []):
            index = block["body_block"]
            if index in EXPECTED:
                for record in entries(index, verified_rows(block, body)):
                    yield table, index, record


def publish(database, report, directory):
    records = list(extract(report))
    if Counter(index for _, index, _ in records) != EXPECTED:
        raise ValueError("Изменилось количество адресованных ячеек")
    return publish_records(database, report, directory, records, ALIAS, TITLE, "Раздел 2.1")


def publish_records(database, report, directory, records, catalog, heading, sheet_name, objects=()):
    sources = [source(report)]
    members = []
    links = {}
    directory.parent.mkdir(parents=True, exist_ok=True)
    if directory.exists():
        raise FileExistsError("Для выпуска укажите новый каталог редакции")
    with closing(connect(database)) as db, db, closing(Workbook()) as book:
        db.execute("BEGIN IMMEDIATE")
        register_questions(db, sources[0]["sha256"], records)
        sheet = book.active
        sheet.title = sheet_name
        charts = records[0][2][2] == "chart"
        coordinates = ("Рисунок", "Блок", "Ряд idx", "Точка idx") if charts else ("Таблица", "Блок", "Строка", "Столбец")
        extra = tuple(dict.fromkeys(k for data, _, _ in records for k in data
                                    if k not in ("number", "caption"))) if charts else ()
        sheet.append((*coordinates, "Вид", "Вариант, образец или ПАУ",
                      "Группа", "Показатель", "Исходная запись", "Вопрос автору", "UUID", "SHA-256 DOCX", *extra))
        for table, block, record in records:
            n, col, role, variant, group, indicator, value, notes = record
            note = " ".join(notes)
            number = table["number"]
            alias = f"report25-b{block}-r{n}-c{col}.html"
            uid = ensure(db, alias)
            kind = KINDS[role]
            sheet.append((number, block, n, col, kind, variant, group, indicator, value, note, uid,
                          sources[0]["sha256"], *(table.get(k) for k in extra)))
            if charts:
                for column in range(25, 29):
                    cell = sheet.cell(sheet.max_row, column)
                    if cell.value is not None:
                        cell.data_type = "s"
            where = f"Таблица {number} · блок {block} · строка {n} · столбец {col}"
            if charts:
                where = f"Рисунок {number} · блок {block} · ряд {n} · точка {col}"
                where += "".join(f" · {k} {table[k]}" for k in extra if table.get(k) is not None)
            if role == "image":
                figure, = table["figures"]
                where += f" · {figure['member']} · строка данных · SHA-256 {figure['sha256']}"
            condition = " · ".join(filter(None, (variant, group)))
            title = f"{number} · {condition} · {indicator}"
            body = ('<!doctype html><html lang="ru"><meta charset="utf-8"><body>'
                    f'<h1>{escape(title)}</h1><p>{escape(table["caption"])}</p>'
                    f'<table><tr><th>Вид</th><th>Запись Word</th><th>Адрес</th></tr>'
                    f'<tr><td>{kind}</td><td>{escape(value)}</td><td>{escape(where)}</td></tr></table>'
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
        for column in range(13, sheet.max_column + 1):
            cell = sheet.cell(1, column)
            sheet.column_dimensions[cell.column_letter].width = 68 if "SHA-256" in cell.value else 36
        if objects:
            index = book.create_sheet("Рисунки и формулы")
            index.append(("Вид", "Блок", "Блок подписи", "Подпись", "Часть DOCX", "SHA-256 части"))
            for item in objects:
                index.append(item)
            index.freeze_panes = "D2"
            index.auto_filter.ref = index.dimensions
            for col, width in zip("ABCDEF", (20, 10, 17, 90, 38, 68)):
                index.column_dimensions[col].width = width
        name = ensure(db, catalog)
        page = directory / (name + ".html")
        body = ('<!doctype html><html lang="ru"><meta charset="utf-8"><body>'
                f'<h1>{escape(heading)}</h1><p>Выберите строку, чтобы сохранить карточку с адресом в отчёте.</p>'
                + "".join(f"<details><summary>{escape(caption)} ({len(items)})</summary><ul>"
                          + "".join(items) + "</ul></details>" for caption, items in links.items()))
        data = pack(body, catalog, heading, sources, [], members)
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
