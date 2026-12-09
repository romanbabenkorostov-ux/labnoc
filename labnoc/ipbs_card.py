"""Автономная карточка выбранной архивной редакции ряда ИПБС 1.5.1."""
import argparse
from contextlib import closing
from html import escape
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from .provenance import export_revision
from .workbook_link import workbook_link

TITLE = "ИПБС, таблица 1.5.1 · ЛабНОЦ 2024"
HEADERS = ("Металл", "Форма", "Уровень", "ИПБС, % от контроля", "Лист Excel", "Ячейка",
           "Блок Word", "Строка", "Столбец", "Часть ячейки")
LEGEND = ("В отчёте значения записаны через дробь. Часть 1 соответствует микрочастицам, "
          "часть 2 — наночастицам. Блок отсчитывается от начала тела DOCX, нумерация с единицы.")


def add_row(sheet, values):
    sheet.append(values)
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = "s"
        elif type(cell.value) is float:
            cell.value = repr(cell.value)
            cell.data_type = "n"


def render(document):
    observations = document["observations"]
    first = observations[0]
    meta = [("Редакция ряда", document["id"]), ("Зарегистрирована", document["recordedAt"]),
            ("Автор регистрации", document["author"]), ("Основание", document["reason"]),
            ("Среда", first["environment"]), ("Агрегация", first["aggregation"])]
    if document.get("previous"):
        meta.append(("Предыдущая редакция", document["previous"]))
    for label, src in zip(("Excel", "Word"), document["sources"], strict=True):
        meta.extend([(f"Источник {label}", src["filename"]), (f"SHA-256 {label}", src["sha256"])])

    def cells(tag, values):
        return "".join(f"<{tag}>{escape(str(value))}</{tag}>" for value in values)

    parts = ['<!doctype html><html lang="ru"><meta charset="utf-8">',
             f"<title>{TITLE}</title><style>body{{font:16px system-ui;margin:2rem;color:#173733}}"
             "table{border-collapse:collapse}th,td{padding:.45em;border:1px solid #aaa}"
             "th{background:#e5f1eb}dd{overflow-wrap:anywhere}</style>",
             f"<h1>{TITLE}</h1><p>{len(observations)} наблюдений</p><dl>"]
    with closing(Workbook()) as workbook:
        info = workbook.active
        info.title = "Паспорт"
        add_row(info, ("Ряд", TITLE))
        for key, value in meta:
            add_row(info, (key, value))
            parts.append(f"<dt>{escape(key)}</dt><dd>{escape(value)}</dd>")
        add_row(info, ("Адрес Word", LEGEND))
        info.column_dimensions["A"].width = 26
        info.column_dimensions["B"].width = 100
        sheet = workbook.create_sheet("Наблюдения")
        sheet.freeze_panes = "D2"
        add_row(sheet, HEADERS)
        for col, header in enumerate(HEADERS, 1):
            sheet.cell(1, col).font = Font(bold=True)
            sheet.column_dimensions[get_column_letter(col)].width = max(15, len(header) + 3)
        sheet.column_dimensions["E"].width = 30
        parts.extend(["</dl>", f"<p>{LEGEND}</p>", "<table><thead><tr>",
                      cells("th", HEADERS), "</tr></thead><tbody>"])
        for obs in observations:
            book, report = obs["locations"]
            values = (obs["substance"], obs["form"], obs["level"], obs["value"],
                      book["sheet"], book["cell"], report["block"], report["row"],
                      report["column"], report["component"])
            add_row(sheet, values)
            parts.append("<tr>" + cells("td", values) + "</tr>")
        sheet.auto_filter.ref = sheet.dimensions
        parts.extend(["</tbody></table>", workbook_link(workbook, "ipbs-1.5.1.xlsx"), "</html>"])
    return "\n".join(parts)


def export(database, revision, output):
    if output.suffix.lower() != ".html" or output.resolve() == database.resolve():
        raise ValueError("Укажите отдельный выходной файл .html")
    html = render(export_revision(database, revision))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("revision")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    export(args.database, args.revision, args.output)
