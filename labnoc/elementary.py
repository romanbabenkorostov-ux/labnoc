"""Выпуск элементарных экспериментов из адресно проверенных таблиц ЛабНОЦ."""
import argparse
from collections import defaultdict
from contextlib import closing
from html import escape
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.utils.cell import coordinate_from_string
from .measurement_book import HEADERS, REACTION, create, validate

from .archive2025 import field_unit
from openpyxl.utils import column_index_from_string
from .elementary_profiles import thresholds, workbook24
from .chart_check2025 import compare as compare_figures
from .check_ipbs import compare
from .portable_html import pack, read_package, sha, uri


def source(path):
    digest = sha(path.read_bytes())
    return {"type": "SourceFile", "id": "urn:sha256:" + digest,
            "filename": path.name, "sha256": digest}


def write_group(directory, slug, title, groups, sources):
    members = []
    links = []
    measurements = []
    for (condition, indicator), rows in groups.items():
        name = f"{slug}-{rows[0][0].lower()}.html"
        heading = f"{title} · {condition} · {indicator}"
        body = f'<!doctype html><html lang="ru"><meta charset="utf-8"><body><h1>{escape(heading)}</h1>'
        body += "<table><tr><th>Адрес</th><th>Значение</th><th>Основание</th></tr>"
        for row in rows:
            body += "<tr>" + "".join(f"<td>{escape(str(value))}</td>" for value in row) + "</tr>"
        body += "</table><h2>Источники</h2>" + "".join(
            f"<p>{escape(item['filename'])} · {item['sha256']}</p>" for item in sources)
        # В ведомости 2025 года верхняя матрица содержит повторности,
        # нижняя — опубликованные значения валового содержания.
        repeats = slug in ("small25", "large25") and coordinate_from_string(rows[0][0])[1] < 23
        observations = []
        if repeats:
            body += "<p>Три строки исходной ведомости — независимые повторности опыта для учёта пространственной неоднородности почвы. Уровень подтверждён владельцем данных.</p>"
        for ordinal, (address, value, evidence) in enumerate(rows, 1):
            if address.startswith(("Рисунок", "Таблица", "Абзац")):
                kind = "опубликованное значение"
            elif repeats:
                kind = "повторность опыта"
            elif slug.startswith("sheet24-"):
                kind = "агрегат"
            elif slug.startswith("sheet26-"):
                kind = "норматив"
            else:
                kind = "опубликованное значение"
            observation = {"lab:address": address, "lab:value": value, "lab:evidence": evidence,
                           "lab:role": "publication" if address.startswith(("Рисунок", "Таблица", "Абзац")) else "sourceValue"}
            unit_id = None
            if kind == "повторность опыта":
                column, row_number = coordinate_from_string(address)
                unit_id = field_unit(column_index_from_string(column), row_number)
                observation.update({"lab:role": "replicate", "lab:replicationLevel": "experimentalUnit",
                                    "lab:experimentalUnit": unit_id, "lab:repeat": ordinal})
            observations.append(observation)
            measurements.append((name, condition, "См. условия и источник", indicator, kind,
                                 ordinal if kind == "повторность опыта" else None,
                                 "среднее" if kind == "агрегат" else None, None, value, None, address + " · " + evidence,
                                 None, None, unit_id, None))
        details = {"lab:condition": condition, "lab:indicator": indicator,
                   "lab:observations": observations}
        card = pack(body, name, heading, sources, [], elementary=details)
        digest = sha(card)
        members.append({"filename": name, "sha256": digest, "lab:kind": "card",
                        "lab:cardId": read_package(card)["id"]})
        from .catalog_files import download_name
        members[-1]["filename"] = download_name(name)
        links.append(f'<p><a download="{download_name(name)}" data-member="{digest}" href="{uri(card, "text/html")}">{escape(heading)}</a></p>')
    with closing(Workbook()) as workbook:
        evidence = workbook.active
        evidence.title = "Источники"
        evidence.append(("Файл", "SHA-256"))
        for item in sources:
            evidence.append((item["filename"], item["sha256"]))
        evidence.append(("Элемент", "Адрес", "Значение", "Основание"))
        for rows in groups.values():
            element = f"{slug}-{rows[0][0].lower()}.html"
            for row in rows:
                evidence.append((element, *row))
        primary = create(workbook, title, (r[1] for r in measurements), (r[2] for r in measurements))
        published = None
        for row in measurements:
            if row[10].startswith(("Рисунок", "Таблица")):
                if published is None:
                    published = workbook.create_sheet(REACTION + "-публикация")
                    published.append((*HEADERS, "Источник / адрес"))
                published.append(row)
            else:
                primary.append(row)
        validate(workbook)
        workbook.save(directory / f"case-element-{slug}.xlsx")
    filename = f"case-element-{slug}.html"
    body = f'<!doctype html><html lang="ru"><meta charset="utf-8"><body><h1>{escape(title)}</h1>'
    body += "<p>Выберите элементарный эксперимент для сохранения автономной карточки.</p>" + "".join(links)
    (directory / filename).write_bytes(pack(body, filename, title, sources, [], members))
    return len(members)


def publish(inputs, directory):
    directory.mkdir(parents=True, exist_ok=True)
    book_path, = inputs.glob("ЛабНОЦ 2025*.xlsx")
    report25, = inputs.glob("ЛабНОЦ_2025_ИТОГ*.docx")
    sources = [source(book_path), source(report25)]
    figures = {row["cells"][0]: row for row in compare_figures(book_path, report25)["records"]}
    counts = {}
    with closing(load_workbook(book_path, data_only=True)) as book:
        sheet = book["Лист1"]
        for title, slug, starts, last_primary, last_total in (
                ("Большой опыт", "large25", (1, 8), 20, 29),
                ("Маленький опыт", "small25", (15,), 14, 27)):
            groups = defaultdict(list)
            if sheet.cell(1, starts[0]).value != title:
                raise ValueError(f"Изменилась разметка {title}")
            for start in starts:
                for header, last, width in ((2, last_primary, 5), (23, last_total, 3)):
                    if sheet.cell(header, start).value != "Вариант":
                        raise ValueError("Ожидался столбец вариантов")
                    for row in range(header + 1, last + 1):
                        condition = sheet.cell(row, start).value
                        for col in range(start + 1, start + width + 1):
                            indicator = sheet.cell(header, col).value
                            cell = sheet.cell(row, col)
                            note = sheet.title
                            if header == 2 and start in (1, 8):
                                number = sheet.cell(row, start + 6)
                                note += f" · № ({number.coordinate}): {number.value if number.value is not None else 'не указан'}"
                            groups[condition, indicator].append((cell.coordinate, cell.value, note))
            for records in groups.values():
                figure = figures[records[0][0]]
                if [r[0] for r in records] != figure["cells"]:
                    raise ValueError("Разные адреса повторностей в профиле рисунка и в таблице")
                records.append((f"Рисунок {figure['figure']}, ряд {figure['series']}, точка {figure['point_index']}",
                                figure["chart_raw"], "Опубликованное значение · " + figure["part"]))
            counts[slug] = write_group(directory, slug, title + " 2025", groups, sources)
    workbook, = inputs.glob("данные 1.5*.xlsx")
    report, = inputs.glob("*2024_стр226-312.docx")
    from .elementary_text import write_copper_table
    write_copper_table(workbook, report, directory / "cu70-text.xlsx")
    compared = {pair["cell"]: pair for pair in compare(workbook, report)}
    for slug, title, groups in workbook24(workbook, compared):
        sources = [source(workbook), source(report)] if slug == "sheet24-2" else [source(workbook)]
        counts[slug] = write_group(directory, slug, title, groups, sources)
    threshold_book, = inputs.glob("данные 3.3*.xlsx")
    for slug, title, groups in thresholds(threshold_book):
        counts[slug] = write_group(directory, slug, title, groups, [source(threshold_book)])
    index = directory / "index.html"
    if index.exists():
        html = index.read_text("utf8")
        marker = '<section id="elementary">'
        links = []
        for slug, count in counts.items():
            name = f"case-element-{slug}.html"
            title = read_package((directory / name).read_bytes())["lab:title"]
            links.append(f'<li><a href="{name}">{escape(title)}</a> · {count} · <a href="case-element-{slug}.xlsx">Excel</a></li>')
        section = marker + "<h2>Элементарные эксперименты по таблицам</h2><ul>" + "".join(links) + "</ul></section>"
        if marker in html:
            start = html.index(marker)
            html = html[:start] + html[html.index("</section>", start) + len("</section>"):]
        index.write_text(html.replace("</body>", section + "</body>"), "utf8")
    from .catalog_files import finalize
    finalize(directory)
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(publish(args.inputs, args.directory))
