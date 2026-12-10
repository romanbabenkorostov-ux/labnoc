"""Выпуск Excel-задания по согласованному плану."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4, uuid5

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from . import assignment, design
from .provenance import archive_writer


def issue(path, draft_id, revision, output):
    if output.suffix.lower() != ".xlsx":
        raise ValueError("Укажите выходной файл .xlsx")
    if output.exists():
        raise FileExistsError(output)
    draft = assignment.read(path, draft_id)
    snapshot = design.read(path, revision)
    plan = snapshot.get("work_plan")
    if not plan or plan["draft"] != draft_id:
        raise ValueError("Выбранная версия дизайна не содержит плана для этого черновика")
    with archive_writer(path) as conn:
        row = conn.exec_driver_sql("SELECT id,issued FROM work_order WHERE draft=? AND design=?",
                                   (draft_id, revision)).first()
        if row:
            identifier, issued = row
        else:
            identifier, issued = str(uuid4()), datetime.now(timezone.utc).isoformat()
            conn.exec_driver_sql("INSERT INTO work_order VALUES (?,?,?,?)", (identifier, draft_id, revision, issued))
    criteria = draft["criteria"]
    with closing(Workbook()) as book:
        info = book.active
        info.title = "Задание"
        approval = plan["approval"]
        metadata = [("Задание", identifier), ("Выпущено (UTC)", issued), ("Черновик", draft_id),
                    ("Поиск", draft["search_id"]), ("Редакция ряда", draft["revision"]),
                    ("Дизайн", revision), ("Описание", snapshot["description"]),
                    ("Согласование", approval["file"]), ("Запись", approval["locator"]),
                    ("SHA-256 согласования", approval["sha256"]), ("Вещество", criteria["substance"]),
                    ("Среда", criteria["environment"]), ("Показатель", criteria["indicator"]),
                    ("Форма", criteria.get("form")), ("Уровень", criteria.get("level")),
                    ("Метод", plan["method"]), ("Единица", plan["unit"]),
                    ("Заполнение", "Внесите значение и при необходимости комментарий в строку соответствующей повторности.")]
        for label, value in metadata:
            info.append([label, value])
            if isinstance(value, str):
                info.cell(info.max_row, 2).data_type = "s"
        info.column_dimensions["A"].width = 28
        info.column_dimensions["B"].width = 90
        sheet = book.create_sheet("Результаты")
        sheet.append(["Ключ строки", "Вариант", "Повторность", "Значение", "Комментарий"])
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for col, width in enumerate((40, 35, 18, 19, 50), 1):
            sheet.column_dimensions[get_column_letter(col)].width = width
        sheet.freeze_panes = "D2"
        row_number = 1
        for index, variant in enumerate(plan["variants"], 1):
            for repeat in range(1, variant["repeats"] + 1):
                key = str(uuid5(UUID(identifier), f"{index}/{repeat}"))
                sheet.append([key, variant["name"], repeat, None, None])
                row_number += 1
                sheet.cell(row_number, 2).data_type = "s"
        sheet.auto_filter.ref = sheet.dimensions
        stream = BytesIO()
        book.save(stream)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as target:
        target.write(stream.getvalue())
    return identifier


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("draft")
    parser.add_argument("design")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(issue(args.database, args.draft, args.design, args.output))
