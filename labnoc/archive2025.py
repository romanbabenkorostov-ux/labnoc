"""Карточки двух опытов исходной книги 2025 года для сверки с отчётом."""
import argparse
import hashlib
from contextlib import closing
from html import escape
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter


from .sites import load_sites, render_sites


def cell_text(cell):
    if cell.value is None:
        return "нет значения"
    return escape(str(cell.value))


def render_block(sheet, start, indicators, header, first, last):
    rows = []
    cols = list(range(start, start + indicators + 1))
    for number in [header, *range(first, last + 1)]:
        tag = "th" if number == header else "td"
        cells = [f"<{tag}>{number}</{tag}>"]
        for col in cols:
            cell = sheet.cell(number, col)
            cells.append(f'<{tag} title="{cell.coordinate}">{cell_text(cell)}</{tag}>')
        rows.append("<tr>" + "".join(cells) + "</tr>")
    return "<table>" + "".join(rows) + "</table>"


def export(book_path, directory, sites_path=None):
    with book_path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    sites = load_sites(sites_path, digest)
    directory.mkdir(parents=True, exist_ok=True)
    with closing(load_workbook(book_path, data_only=True)) as book:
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
            parts.append(render_sites(sites.get(slug, [])))
            for start, last_primary, last_total in blocks:
                column = get_column_letter(start)
                parts.extend([f"<h2>Показатели, блок {column}</h2>",
                              render_block(sheet, start, 6 if title == "Большой опыт" else 5, 2, 3, last_primary),
                              "<h2>Валовое содержание</h2>",
                              render_block(sheet, start, 3, 23, 24, last_total)])
            parts.append("<h2>Вопросы для выпуска</h2><ul><li>Кто подтвердит дизайн и привязку к отчёту?</li><li>Какие исполнители отвечают за показатели?</li><li>Кто проводит нормоконтроль?</li></ul></html>")
            (directory / f"2025-{slug}.html").write_text("\n".join(parts), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sites", type=Path, help="Места наблюдения для конкретной версии книги (JSON)")
    args = parser.parse_args()
    export(args.workbook, args.output, args.sites)
