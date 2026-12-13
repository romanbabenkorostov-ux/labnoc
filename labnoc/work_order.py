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

from . import assignment, design, work_profile, measurement_book
from .provenance import archive_writer


RESULT_HEADERS = ("Ключ строки", "Вариант", "Повторность", "Значение", "Комментарий")


def result_headers(plan):
    if any(v.get("determinations") for v in plan["variants"]):
        return (*RESULT_HEADERS[:2], "Строка варианта", *RESULT_HEADERS[3:])
    return RESULT_HEADERS


def order_fields(identifier, issued, draft, snapshot):
    plan = snapshot["work_plan"]
    approval = plan["approval"]
    criteria = draft["criteria"]
    original = [(label + " при поиске", value) for label, value in design.research_fields(draft.get("research", {}))]
    return [("Задание", identifier), ("Выпущено (UTC)", issued), ("Черновик", draft["id"]),
                    ("Поиск", draft["search_id"]), ("Редакция ряда", draft["revision"]),
                    ("Дизайн", snapshot["id"]), ("Описание", snapshot["description"]),
                    ("Согласование", approval["file"]), ("Запись", approval["locator"]),
                    ("SHA-256 согласования", approval["sha256"]), ("Вещество", criteria["substance"]),
                    ("Среда", criteria["environment"]), ("Показатель", criteria["indicator"]),
                    ("Форма", criteria.get("form")), ("Уровень", criteria.get("level")),
                    ("Метод", plan["method"]), ("Единица", plan["unit"]),
                    ("Заполнение", "Внесите значение и при необходимости комментарий в строку соответствующей повторности.")] + design.research_fields(snapshot) + original


def planned_rows(identifier, plan):
    for index, variant in enumerate(plan["variants"], 1):
        for repeat in range(1, variant["repeats"] + 1):
            yield str(uuid5(UUID(identifier), f"{index}/{repeat}")), variant["name"], repeat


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
        row = conn.exec_driver_sql("SELECT id,issued,profile_version FROM work_order WHERE draft=? AND design=?",
                                   (draft_id, revision)).first()
        if row:
            identifier, issued, profile_version = row
        else:
            identifier, issued = str(uuid4()), datetime.now(timezone.utc).isoformat()
            profile_version = 1
            conn.exec_driver_sql("INSERT INTO work_order (id,draft,design,issued,profile_version) VALUES (?,?,?,?,?)",
                                 (identifier, draft_id, revision, issued, profile_version))
    with closing(Workbook()) as book:
        info = book.active
        info.title = "Задание"
        metadata = order_fields(identifier, issued, draft, snapshot)
        for label, value in metadata:
            info.append([label, value])
            if isinstance(value, str):
                info.cell(info.max_row, 2).data_type = "s"
        info.column_dimensions["A"].width = 28
        info.column_dimensions["B"].width = 90
        sheet = book.create_sheet("Результаты")
        sheet.append(result_headers(plan))
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for col, width in enumerate((40, 35, 18, 19, 50), 1):
            sheet.column_dimensions[get_column_letter(col)].width = width
        sheet.freeze_panes = "D2"
        for row_number, (key, name, repeat) in enumerate(planned_rows(identifier, plan), 2):
            sheet.append([key, name, repeat, None, None])
            sheet.cell(row_number, 2).data_type = "s"
        sheet.auto_filter.ref = sheet.dimensions
        if profile_version:
            work_profile.write(book, work_profile.document(identifier, draft, snapshot, planned_rows(identifier, plan)))
        measurement_book.attach_order(book, identifier, draft, snapshot, planned_rows(identifier, plan))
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
