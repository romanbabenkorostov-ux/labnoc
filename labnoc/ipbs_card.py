"""Автономная карточка выбранной архивной редакции ряда ИПБС 1.5.1."""
import argparse
from contextlib import closing
from html import escape
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from . import ratios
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


def append_table(workbook, parts, name, headers, rows, sheet_column):
    sheet = workbook.create_sheet(name)
    sheet.freeze_panes = "D2"
    parts.append("<table><thead>")
    for index, values in enumerate((headers, *rows)):
        tag = "td" if index else "th"
        parts.append("<tr>" + "".join(f"<{tag}>{escape(str(v))}</{tag}>" for v in values) + "</tr>")
        if index == 0:
            parts.append("</thead><tbody>")
        add_row(sheet, values)
    for col, header in enumerate(headers, 1):
        sheet.cell(1, col).font = Font(bold=True)
        sheet.column_dimensions[get_column_letter(col)].width = max(15, len(header) + 3)
    sheet.column_dimensions[sheet_column].width = 30
    sheet.auto_filter.ref = sheet.dimensions
    parts.append("</tbody></table>")


def render(document, derived=None):
    observations = document["observations"]
    first = observations[0]
    meta = [("Редакция ряда", document["id"]), ("Зарегистрирована", document["recordedAt"]),
            ("Автор регистрации", document["author"]), ("Основание", document["reason"]),
            ("Среда", first["environment"]), ("Агрегация", first["aggregation"])]
    if document.get("previous"):
        meta.append(("Предыдущая редакция", document["previous"]))
    for label, src in zip(("Excel", "Word"), document["sources"], strict=True):
        meta.extend([(f"Источник {label}", src["filename"]), (f"SHA-256 {label}", src["sha256"])])

    if derived:
        if derived["revision"] != document["id"]:
            raise ValueError("Коэффициенты относятся к другой редакции")
        meta.append(("Формула таблицы 1.5.2", "(100 − ИПБС нано) / (100 − ИПБС микро)"))
    else:
        meta.append(("Таблица 1.5.2", "Коэффициенты для этой редакции ещё не зарегистрированы"))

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
        parts.extend(["</dl>", f"<p>{LEGEND}</p>", "<h2>Наблюдения · таблица 1.5.1</h2>"])
        rows = []
        for obs in observations:
            book, report = obs["locations"]
            rows.append((obs["substance"], obs["form"], obs["level"], obs["value"],
                         book["sheet"], book["cell"], report["block"], report["row"],
                         report["column"], report["component"]))
        append_table(workbook, parts, "Наблюдения", HEADERS, rows, "E")
        if derived:
            parts.append("<h2>Коэффициенты · таблица 1.5.2</h2>")
            headers = ("Металл", "Уровень", "Лист Excel", "Ячейка микро", "ИПБС микро, %",
                       "Ячейка нано", "ИПБС нано, %", "Расчёт", "В отчёте", "Блок Word", "Строка", "Столбец")
            keys = ("metal", "level", "sheet", "micro_cell", "micro_value", "nano_cell", "nano_value",
                    "calculated", "reported", "block", "row_num", "col_num")
            rows = [tuple(row[k] for k in keys) for row in derived["coefficients"]]
            append_table(workbook, parts, "Коэффициенты", headers, rows, "C")
        from .measurement_book import attach_data
        attach_data(workbook, TITLE, (
            (f"{r[4]}!{r[5]}", " · ".join(str(v) for v in r[:3]), "Чернозем обыкновенный",
             "ИПБС", "агрегат", None, "среднее", None, r[3], "% от контроля")
            for r in list(workbook["Наблюдения"].values)[1:]))
        parts.extend([workbook_link(workbook, "ipbs-1.5.1.xlsx"), "</html>"])
    return "\n".join(parts)


def export(database, revision, output):
    if output.suffix.lower() != ".html" or output.resolve() == database.resolve():
        raise ValueError("Укажите отдельный выходной файл .html")
    html = render(export_revision(database, revision), ratios.export(database, revision, optional=True))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(html, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("revision")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    export(args.database, args.revision, args.output)
