"""Карточки двух опытов исходной книги 2025 года для сверки с отчётом."""
import argparse
import hashlib
from contextlib import closing
from html import escape
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from .workbook_link import workbook_link
from .design import research_fields, ROLES, read
from .sites import load_sites, render_sites


def field_unit(column, row):
    """Локальный ключ единицы опыта по ячейке варианта в исходной ведомости."""
    start = 1 if column < 8 else 8 if column < 15 else 15
    return f"ЛабНОЦ-2025/Лист1!{get_column_letter(start)}{row}"


def cell_text(cell):
    if cell.value is None:
        return "нет значения"
    return escape(str(cell.value))


def render_block(sheet, start, end, header, last):
    rows = []
    cols = range(start, end + 1)
    for number in range(header, last + 1):
        tag = "th" if number == header else "td"
        cells = [f"<{tag}>{number}</{tag}>"]
        for col in cols:
            cell = sheet.cell(number, col)
            cells.append(f'<{tag} title="{cell.coordinate}">{cell_text(cell)}</{tag}>')
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return "<table>" + "".join(rows) + "</table>"


def excel_download(sheet, sections, title, slug, filename, digest, design):
    with closing(Workbook()) as workbook:
        info = workbook.active
        info.title = "Паспорт"
        data = workbook.create_sheet(sheet.title)
        info.append(["Опыт", title])
        info.append(["Исходная книга", filename])
        info.append(["SHA-256 книги", digest])
        info.append(["Версия дизайна", design["ordinal"] if design else "не выбрана"])
        info.append(["Идентификатор версии", design["id"] if design else None])
        for label, value in research_fields(design or {}):
            info.append([label, value])
            info.cell(info.max_row, 2).data_type = "s"
        info.append(["Раздел", "Диапазон в исходной книге и выгрузке"])
        info.column_dimensions["A"].width = 28
        info.column_dimensions["B"].width = 78
        for label, start, end, header, last in sections:
            bounds = f"{get_column_letter(start)}{header}:{get_column_letter(end)}{last}"
            info.append([label, f"{sheet.title}!{bounds}"])
            for row in sheet.iter_rows(min_row=header, max_row=last, min_col=start, max_col=end):
                for cell in row:
                    target = data[cell.coordinate]
                    # openpyxl округляет float при записи. Явное представление
                    # сохраняет значение при чтении числовой ячейки из XLSX.
                    target.value = repr(cell.value) if type(cell.value) is float else cell.value
                    target.data_type = cell.data_type
                    target.number_format = cell.number_format
                    if cell.row == header:
                        target.font = Font(bold=True)
                        data.column_dimensions[cell.column_letter].width = max(
                            data.column_dimensions[cell.column_letter].width,
                            min(52, max(18, len(str(cell.value)) + 2)))
        data.sheet_view.topLeftCell = f"{get_column_letter(sections[0][1])}1"
        from .measurement_book import attach_data
        records = []
        for _, start, end, header, last in sections:
            for n in range(header + 1, last + 1):
                variant = sheet.cell(n, start).value
                for c in range(start + 1, end + 1):
                    indicator = sheet.cell(header, c).value
                    if indicator == "№":
                        continue
                    cell = sheet.cell(n, c)
                    repeat = (n - header - 1) % 3 + 1 if header == 2 else None
                    records.append((f"{start}/{header}/{variant}/{indicator}", variant, "Не указана в ведомости",
                                    indicator, "повторность опыта" if repeat else "опубликованное значение",
                                    repeat, None, None, cell.value, None, cell.coordinate, None, None,
                                    field_unit(start, n) if repeat else None, None))
        attach_data(workbook, title, records,
                    ((a["role"], a["full_name"]) for a in (design or {}).get("assignments", [])))
        return workbook_link(workbook, f"2025-{slug}.xlsx")


def render_evidence(source):
    return (f"{escape(source['file'])}, {escape(source['locator'])}"
            f"<br>SHA-256 <code>{escape(source['sha256'])}</code>")


def render_design(design):
    parts = [f"<h2>Дизайн опыта · версия {design['ordinal']}</h2>",
             f"<p>{escape(design['description'])}</p>",
             f"<p>Идентификатор версии <code>{escape(design['id'])}</code></p>",
             f"<p>Основание дизайна — {render_evidence(design['evidence'])}</p>"]
    for label, value in research_fields(design):
        parts.append(f"<p>{label} — {escape(value)}</p>")
    if design.get("files"):
        parts.append("<h3>Файлы опыта</h3><ul>")
        for attachment in design["files"]:
            parts.append(f"<li>{escape(attachment['description'])} — "
                         f"<code>{escape(attachment['file'])}</code>, {attachment['bytes']} байт, "
                         f"SHA-256 <code>{escape(attachment['sha256'])}</code></li>")
        parts.append("</ul>")
    roles = set()
    if design["assignments"]:
        parts.append("<h3>Назначения</h3><table><tr><th>Роль</th><th>Специалист</th>"
                     "<th>Область ответственности</th><th>Основание</th></tr>")
        for item in design["assignments"]:
            roles.add(item["role"])
            parts.append(f"<tr><td>{escape(item['role'])}</td><td>{escape(item['full_name'])}</td>"
                         f"<td>{escape(item['scope'])}</td><td>{render_evidence(item['evidence'])}</td></tr>")
        parts.append("</table>")
    open_roles = [escape(role) for role in ROLES if role not in roles]
    if open_roles:
        parts.append("<p>Роли без документированного назначения — " + ", ".join(open_roles) + ".</p>")
    return "".join(parts)


def export(book_path, directory, sites_path=None, *, database=None, large_design=None, small_design=None):
    source = book_path.read_bytes()
    digest = hashlib.sha256(source).hexdigest()
    sites = load_sites(sites_path, digest)
    if bool(database) != bool(large_design or small_design):
        raise ValueError("Укажите базу и хотя бы одну версию дизайна")
    designs = {}
    for slug, revision in (("large", large_design), ("small", small_design)):
        if revision is None:
            continue
        design = read(database, revision)
        if design["experiment"] != f"labnoc-2025-{slug}":
            raise ValueError(f"Дизайн {revision} зарегистрирован для другого опыта")
        evidence = design["evidence"]
        if evidence["file"].casefold() == book_path.name.casefold() and evidence["sha256"] != digest:
            raise ValueError("Содержимое книги отличается от основания дизайна")
        designs[slug] = design
    directory.mkdir(parents=True, exist_ok=True)
    with closing(load_workbook(BytesIO(source), data_only=True)) as book:
        sheet = book["Лист1"]
        regions = [(1, 20, 29), (8, 20, 29), (15, 14, 27)]
        if [sheet[a].value for a in ("A1", "O1")] != ["Большой опыт", "Маленький опыт"]:
            raise ValueError("Разметка листа отличается от исходного примера 2025 года")
        for start, _, _ in regions:
            if any(sheet.cell(r, start).value != "Вариант" for r in (2, 23)):
                raise ValueError("Проверьте положение таблиц вариантов")
        for title, slug, blocks, report in [
            ("Большой опыт", "large", regions[:2], "раздел 2.1.4, рисунки 2.1.28–2.1.31 (блоки 430, 436, 445, 453)"),
            ("Маленький опыт", "small", regions[2:], "раздел 2.3, рисунки 2.3.8–2.3.11 (блоки 822, 828, 836, 844)"),
        ]:
            parts = [
                '<!doctype html><html lang="ru"><meta charset="utf-8">',
                f"<title>{title} — ЛабНОЦ 2025</title>",
                "<style>body{font:16px system-ui;margin:2rem;color:#173733}table{border-collapse:collapse;margin-bottom:2em}th,td{border:1px solid #aaa;padding:.4em}th{background:#e5f1eb}code{overflow-wrap:anywhere}</style>",
                f"<h1>{title}</h1><p>Архивная карточка для сверки. Источник: {escape(book_path.name)}, лист «Лист1». Первый столбец каждой таблицы указывает строку Excel, подсказка ячейки — её адрес.</p>",
                f"<p>SHA-256 книги: <code>{digest}</code></p><p>Связанный фрагмент отчёта ЛабНОЦ за 2025 год: {report}. Номер блока отсчитывается от начала тела DOCX.</p>",
            ]
            if slug in designs:
                parts.append(render_design(designs[slug]))
            parts.append(render_sites(sites.get(slug, []), slug, title, digest))
            sections = []
            for start, last_primary, last_total in blocks:
                column = get_column_letter(start)
                sections.append((f"Показатели, блок {column}", start,
                                 start + (6 if slug == "large" else 5), 2, last_primary))
                sections.append((f"Валовое содержание, блок {column}", start, start + 3, 23, last_total))
            parts.append(excel_download(sheet, sections, title, slug, book_path.name, digest, designs.get(slug)))
            for label, start, end, header, last in sections:
                parts.extend([f"<h2>{label}</h2>", render_block(sheet, start, end, header, last)])
            questions = ["Кто подтвердит дизайн и привязку к отчёту?"]
            if slug not in designs:
                questions.extend(["Какие исполнители отвечают за показатели?", "Кто проводит нормоконтроль?"])
            parts.append("<h2>Вопросы для выпуска</h2><ul>" +
                         "".join(f"<li>{q}</li>" for q in questions) + "</ul></html>")
            (directory / f"2025-{slug}.html").write_text("\n".join(parts), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sites", type=Path, help="Места наблюдения для конкретной версии книги (JSON)")
    parser.add_argument("--database", type=Path, help="Архив версий дизайна SQLite")
    parser.add_argument("--large-design", help="Идентификатор версии большого опыта")
    parser.add_argument("--small-design", help="Идентификатор версии маленького опыта")
    args = parser.parse_args()
    export(args.workbook, args.output, args.sites, database=args.database,
           large_design=args.large_design, small_design=args.small_design)
