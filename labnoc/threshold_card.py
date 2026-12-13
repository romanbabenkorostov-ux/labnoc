"""Автономная карточка архивных интервалов книги 3.3."""
import argparse
from collections import defaultdict
from contextlib import closing
from html import escape
from io import BytesIO
from itertools import groupby
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import PatternFill

from .thresholds33 import BANDS, audit_bytes
from .workbook_link import workbook_link


def address(record):
    return record["sheet"], record["cell"]


def review_notes(result):
    records = {address(r): r for r in result["records"]}
    issues = []
    for pair in result["comparisons"]:
        if not pair["equal"]:
            issues.append(("Разные границы для одних условий", records[tuple(pair["first"])],
                           records[tuple(pair["second"])]))
    for left, right in result["discontinuities"]:
        issues.append(("Несовпадение соседних границ", left, right))
    return issues


def export(source, output):
    if output.suffix.lower() != ".html" or output.resolve() == source.resolve():
        raise ValueError("Укажите отдельный выходной файл .html")
    content = source.read_bytes()
    result = audit_bytes(content, source.name)
    issues = review_notes(result)
    notes = defaultdict(list)
    for index, (reason, left, right) in enumerate(issues, 1):
        for item, peer in ((left, right), (right, left)):
            notes[address(item)].append((index, f"{reason}. {peer['sheet']}!{peer['cell']} — {peer['raw']}"))
    title = "Книга 3.3 · Концентрации и снижение ИПБС"
    parts = ['<!doctype html><html lang="ru"><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width,initial-scale=1">',
             f"<title>{title}</title><style>body{{font:16px system-ui;margin:2rem;color:#173733}}"
             "table{border-collapse:collapse}td,th{border:1px solid #aaa;padding:.4em;text-align:left}"
             ".scroll{overflow-x:auto}code{overflow-wrap:anywhere}.review{background:#fff0c2}"
             ".raw{white-space:pre}</style>", f"<h1>{title}</h1>",
             f"<p>Источник — {escape(source.name)}<br>SHA-256 <code>{result['sha256']}</code></p>"]
    with closing(load_workbook(BytesIO(content))) as workbook:
        info = workbook.create_sheet("Сверка", 0)
        info.column_dimensions["A"].width = 45
        info.column_dimensions["B"].width = 75
        info.column_dimensions["C"].width = 65
        info.append(["Источник", source.name])
        info.append(["SHA-256", result["sha256"]])
        info.append(["Межлистовых пар", len(result["comparisons"])])
        info.append(["Совпали границы", sum(p["equal"] for p in result["comparisons"])])
        info.append(["Причина сверки", "Первая запись", "Вторая запись"])
        parts.append("")
        download_position = len(parts) - 1
        if issues:
            parts.append("<h2>Записи для сверки</h2><ol>")
        for index, (reason, left, right) in enumerate(issues, 1):
            values = [f"{r['sheet']}!{r['cell']} — {r['raw']}" for r in (left, right)]
            info.append([reason, *values])
            parts.append(f'<li id="issue-{index}">{escape(reason)}. ' +
                         " / ".join(escape(v) for v in values) + "</li>")
        if issues:
            parts.append("</ol>")
        for (sheet, coord), entries in notes.items():
            cell = workbook[sheet][coord]
            cell.fill = PatternFill("solid", fgColor="FFF0C2")
            cell.comment = Comment("\n".join(note for _, note in entries), "ПочваКонтроль")
        workbook.active = 0
        from .measurement_book import attach_data
        attach_data(workbook, title, (
            (r["sheet"] + "!" + r["cell"], r["substance"], r["soil"], "Снижение ИПБС " + r["band"],
             "норматив", None, None, None, r["raw"], r["unit"]) for r in result["records"]))
        parts[download_position] = workbook_link(workbook, "thresholds-3.3.xlsx")
    for sheet, records in groupby(result["records"], key=lambda r: r["sheet"]):
        parts.extend([f"<h2>{escape(sheet)}</h2><div class='scroll'><table><thead><tr>",
                      "<th>Почва</th><th>Вещество</th><th>Фон, мг/кг</th>"])
        parts.extend(f"<th>Снижение ИПБС {escape(band)}<br>мг/кг</th>" for band in BANDS)
        parts.append("</tr></thead><tbody>")
        for _, group in groupby(records, key=lambda r: r["substance_cell"]):
            first, *rest = group
            background = "—" if first["background"] is None else str(first["background"])
            parts.append(f"<tr><td>{escape(first['soil'])}</td><td>{escape(first['substance'])}</td>"
                         f"<td>{escape(background)}</td>")
            for record in (first, *rest):
                entries = notes[address(record)]
                links = " ".join(f'<a href="#issue-{i}">Сверка {i}</a>' for i, _ in entries)
                parts.append(f'<td data-cell="{record["cell"]}" class="{"review" if entries else ""}">'
                             f'<span class="raw">{escape(record["raw"])}</span><br>'
                             f'<small>{record["cell"]} {links}</small></td>')
            parts.append("</tr>")
        parts.append("</tbody></table></div>")
    parts.append("</html>")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(parts), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    export(args.workbook, args.output)
