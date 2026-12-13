"""Явные числовые результаты абзаца отчёта, связанные с вариантами таблицы."""
from openpyxl import Workbook
from .coverage15 import scan


def write_copper_table(workbook, report, output):
    result = scan(workbook, report)
    book = Workbook()
    sheet = book.active
    sheet.title = "Результаты из текста"
    sheet.append(["Вещество", "Концентрация", "Показатель", "Снижение, % от контроля",
                  "Источник", "Блок Word", "Связанная книга", "Лист", "Ячейка",
                  "ИПБС в книге, % от контроля"])
    for row in result["cu70_comparison"]:
        sheet.append([row["substance"], row["level"], "ИПБС", row["report_reduction"],
                      report.name, row["report_block"], workbook.name, row["sheet"],
                      row["cell"], row["workbook_percent"]])
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    from .measurement_book import attach_data
    attach_data(book, "Cu 70 нм · блок 452", (
        (row["cell"], row["substance"] + " · " + row["level"], "Чернозем обыкновенный",
         "Снижение ИПБС", "опубликованное значение", None, None, None, row["report_reduction"],
         "% от контроля") for row in result["cu70_comparison"]))
    book.save(output)
    book.close()
