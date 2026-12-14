"""Адреса таблиц, рисунков и формул разделов 2.2–2.4 отчёта 2025 года."""
import argparse
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from . import report21
from .chart_check2025 import CHART, linked_book, linked_cells, points
from .elementary import source
from .portable_html import sha
from .report_index import WORD, text

DUPLICATE = ("Подписи рисунков 2.3.12 и 2.3.13 различаются, но совпадают восемь значений и адреса "
             "Sheet1. Какие ряды относятся к каждому показателю?")

EXPECTED = {788: 6, 914: 16, 926: 16, 931: 16, 985: 5, 991: 2, 993: 10, 996: 10, 1001: 2, 1046: 36}
QUESTIONS = {
    788: "К какому уровню относятся общие границы соседних диапазонов?",
    926: "Что означает величина после ± для площади и где исходные повторности?",
    931: "Что означает величина после ± для параметров листа и где исходные повторности?",
}


def entries(body):
    for block in EXPECTED:
        caption_block = 990 if 991 <= block <= 1001 else block - 1
        caption = text(body[caption_block - 1])
        if block == 914:
            caption += " " + text(body[914])
        table = {"number": caption.split()[1], "caption": caption}
        rows = [[value for value, width in row] for row in report21.grid(body[block - 1])]
        header = rows[0]
        group = ""
        start = 2
        if block == 926:
            group = header[1]
            header = rows[1]
            start = 3
        for n, row in enumerate(rows[start - 1:], start):
            if len(row) == 1:
                group, = row
                continue
            if 985 <= block <= 1001:
                indicator, method, unit = row[-3:]
                yield table, block, (n, len(row) - 1, "method", indicator, unit, "Методика", method, ())
                continue
            role = "reference" if block == 788 else "summary"
            for col, value in enumerate(row[1:], 2):
                notes = [QUESTIONS[block]] if block in QUESTIONS else []
                if value.endswith("±"):
                    notes.append("Какое значение должно следовать за ± в столбце потенциала, мВ?")
                yield table, block, (n, col, role, row[0], group, header[col - 1], value, notes)


def inventory(body, archive):
    rels = ET.fromstring(archive.read("word/_rels/document.xml.rels"))
    targets = {r.get("Id"): r.get("Target") for r in rels}
    for block, element in enumerate(body[649:1084], 650):
        if block in (720, 725, 733, 1005, 1010):
            yield "Формула", block, block, text(element), "word/document.xml", None
        for node in element.iter():
            kind = node.tag.split("}")[-1]
            if kind not in ("chart", "blip"):
                continue
            rid, = [v for k, v in node.attrib.items() if "relationships}" in k]
            member = "word/" + targets[rid]
            index = next(i for i in range(block, block + 3) if text(body[i - 1]).startswith("Рисунок"))
            label = "Диаграмма" if kind == "chart" else "Изображение"
            yield label, block, index, text(body[index - 1]), member, sha(archive.read(member))


def embedded_cells(archive, link):
    """Четыре однолистные книги сверенного DOCX. Читаем v без преобразования в float."""
    raw = archive.read("word/embeddings/" + link["name"])
    with ZipFile(BytesIO(raw)) as book:
        sheet, = ET.fromstring(book.read("xl/workbook.xml")).findall(".//{*}sheet")
        strings = ["".join(t.text or "" for t in item.findall(".//{*}t"))
                   for item in ET.fromstring(book.read("xl/sharedStrings.xml"))]
        cells = {}
        for cell in ET.fromstring(book.read("xl/worksheets/sheet1.xml")).findall(".//{*}c"):
            value = cell.findtext("{*}v")
            if value is not None:
                key = sheet.get("name") + "!" + cell.get("r")
                cells[key] = strings[int(value)] if cell.get("t") == "s" else value
    return sha(raw), cells


def compare_cells(data, cells, references, notes):
    differences = []
    for label, address, cached in references:
        value = cells.get(address)
        data[label + " XLSX"] = value
        if value != cached:
            differences.append(f"{label} {address} (кэш {cached}, книга {value if value is not None else 'нет значения'})")
    data["Сверка"] = "Расхождение" if differences else "Совпадает"
    if differences:
        notes.append(f"Какую запись использовать для {data['Книга']}, {data['Ячейка']}? " + ", ".join(differences))


def chart_entries(objects, archive):
    for kind, block, _, caption, member, digest in objects:
        if kind != "Диаграмма" or block < 856:
            continue
        root = ET.fromstring(archive.read(member))
        link = linked_book(archive, member, root)
        embedded = embedded_cells(archive, link) if link["mode"] == "Internal" else None
        number, indicator = caption.removeprefix("Рисунок ").split("–", 1)
        number = number.strip()
        axis, = root.iter(CHART + "title")
        unit = "".join(axis.itertext())
        for series in root.iter(CHART + "ser"):
            idx = int(series.find(CHART + "idx").get("val"))
            label = series.findtext(f"{CHART}tx/{CHART}v")
            categories = points(series, "cat")
            values = points(series, "val")
            bars = series.find(CHART + "errBars")
            plus, minus = points(bars, "plus"), points(bars, "minus")
            if not (categories.keys() == values.keys() == plus.keys() == minus.keys() == set(range(4))):
                raise ValueError(f"Проверьте индексы точек {member}, ряд {idx}")
            if embedded:
                variants = linked_cells(series, 4, "cat")
                upper = linked_cells(bars, 4, "plus")
                lower = linked_cells(bars, 4, "minus")
            for point, cell in enumerate(linked_cells(series, 4)):
                data = {"number": number, "caption": caption, "Часть DOCX": member, "SHA-256 XML": digest,
                        "Книга": link["name"], "Связь": link["mode"], "Ячейка": cell,
                        "Ось": unit, "Планка +": plus[point], "Планка −": minus[point]}
                notes = [DUPLICATE] if block in (856, 861) else []
                if embedded:
                    book_hash, cells = embedded
                    data.update({"SHA-256 XLSX": book_hash, "Ячейка варианта": variants[point],
                                 "Ячейка +": upper[point], "Ячейка −": lower[point]})
                    compare_cells(data, cells, (
                        ("Значение", cell, values[point]), ("Вариант", variants[point], categories[point]),
                        ("Планка +", upper[point], plus[point]), ("Планка −", lower[point], minus[point])), notes)
                yield data, block, (idx, point, "chart", categories[point], label,
                                    indicator.strip(), values[point], notes)


def publish(database, report, directory, charts=False):
    if source(report)["sha256"] != json.loads(report21.REGISTRY.read_text("utf8"))["sha256"]:
        raise ValueError("Для этой редакции отчёта требуется повторная сверка")
    with ZipFile(report) as archive:
        body = ET.fromstring(archive.read("word/document.xml")).find(WORD + "body")
        objects = list(inventory(body, archive))
        if charts:
            records = list(chart_entries(objects, archive))
            addresses = {(data["number"], row[0], row[1]) for data, _, row in records}
            expected = {(f"2.3.{n}", s, p) for n in range(12, 21) for s in range(2) for p in range(4)}
            if addresses != expected or len(records) != len(expected):
                raise ValueError("Проверьте состав рядов рисунков 2.3.12–2.3.20")
            return report21.publish_records(database, report, directory, records,
                                            "case-report-2025-charts-23.html",
                                            "ЛабНОЦ 2025 · Рисунки 2.3.12–2.3.20", "Точки диаграмм")
    records = list(entries(body))
    if Counter(block for _, block, _ in records) != EXPECTED:
        raise ValueError("Изменилось количество адресованных ячеек")
    return report21.publish_records(database, report, directory, records,
                                    "case-report-2025-sections-22-24.html",
                                    "ЛабНОЦ 2025 · Разделы 2.3–2.4 · Таблицы", "Таблицы 2.3–2.4", objects)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "report", "directory"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--charts", action="store_true", help="Выпустить точки рисунков 2.3.12–2.3.20")
    print(publish(**vars(parser.parse_args())))
