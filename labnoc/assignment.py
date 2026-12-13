"""Черновик задания методисту по сохранённому пустому поиску."""
import argparse
import json
from contextlib import closing
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from .provenance import SERIES, archive_writer, database


def create(path, search_id):
    if not path.is_file():
        raise FileNotFoundError(path)
    with archive_writer(path) as conn:
        matches = conn.exec_driver_sql("SELECT matches FROM observation_search WHERE id=?",
                                       (search_id,)).scalar_one_or_none()
        if matches is None:
            raise ValueError("Поиск с указанным идентификатором отсутствует")
        if json.loads(matches)["observations"]:
            raise ValueError("Для этого запроса уже найдены наблюдения")
        existing = conn.exec_driver_sql("SELECT id FROM assignment_draft WHERE search_id=?",
                                        (search_id,)).scalar_one_or_none()
        if existing:
            return existing
        identifier = str(uuid4())
        conn.exec_driver_sql("INSERT INTO assignment_draft (id,search_id,created) VALUES (?,?,?)",
                             (identifier, search_id, datetime.now(timezone.utc).isoformat()))
        return identifier


def read(path, identifier):
    if not path.is_file():
        raise FileNotFoundError(path)
    engine = database(path)
    try:
        with engine.connect() as conn:
            row = conn.exec_driver_sql("""SELECT d.id,d.created,d.search_id,s.recorded,s.revision,
                s.criteria,s.matches FROM assignment_draft d JOIN observation_search s ON s.id=d.search_id
                WHERE d.id=?""", (identifier,)).mappings().one_or_none()
            if row is None:
                raise ValueError("Черновик с указанным идентификатором отсутствует")
            return dict(id=row["id"], status="черновик", created=row["created"], search_id=row["search_id"],
                        search_recorded=row["recorded"], series=SERIES, revision=row["revision"],
                        criteria=json.loads(row["criteria"]),
                        research=json.loads(row["matches"]).get("research", {}))
    finally:
        engine.dispose()


def workbook(draft, output):
    if output.suffix.lower() != ".xlsx":
        raise ValueError("Укажите файл .xlsx")
    labels = {"substance": "Вещество", "environment": "Среда", "indicator": "Показатель",
              "form": "Форма вещества", "level": "Уровень"}
    with closing(Workbook()) as book:
        sheet = book.active
        sheet.title = "Черновик"
        sheet.column_dimensions["A"].width = 31
        sheet.column_dimensions["B"].width = 78
        sheet.append(["Задание лаборатории", "Черновик для согласования с методистом"])
        sheet.append(["Идентификатор черновика", draft["id"]])
        sheet.append(["Сохранённый поиск", draft["search_id"]])
        sheet.append(["Дата поиска (UTC)", draft["search_recorded"]])
        sheet.append(["Проверенный ряд", draft["series"]])
        sheet.append(["Редакция ряда", draft["revision"] or "На момент поиска редакций не было"])
        sheet.append(["Основание", "В проверенном ряду по указанным условиям совпадений нет."])
        for key, label in labels.items():
            sheet.append([label, draft["criteria"].get(key, "Не задано в запросе")])
            sheet.cell(sheet.max_row, 2).data_type = "s"
        sheet.append(["План опыта", "Заполните выделенные поля перед согласованием задания."])
        for label in ("Проект", "Гипотеза", "Лаборатория", "Исполнитель", "Метод и единица",
                      "Варианты и контроль", "Повторности", "Версия дизайна"):
            key = {"Проект": "project", "Гипотеза": "hypothesis"}.get(label)
            value = draft.get("research", {}).get(key)
            sheet.append([label, value])
            cell = sheet.cell(sheet.max_row, 2)
            if value is not None:
                cell.data_type = "s"
            cell.fill = PatternFill("solid", fgColor="FFF0C2")
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            sheet.row_dimensions[sheet.max_row].height = 30
        sheet["A1"].font = Font(bold=True)
        from .measurement_book import create, validate
        create(book, draft["id"], [], [draft["criteria"]["environment"]])
        validate(book)
        stream = BytesIO()
        book.save(stream)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as target:
        target.write(stream.getvalue())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("create", "show", "xlsx"):
        command = sub.add_parser(name)
        command.add_argument("database", type=Path)
        command.add_argument("identifier", help="ID поиска для create, ID черновика для show и xlsx")
        if name == "xlsx":
            command.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "create":
        print(create(args.database, args.identifier))
    else:
        draft = read(args.database, args.identifier)
        if args.action == "show":
            print(json.dumps(draft, ensure_ascii=False, indent=2))
        else:
            workbook(draft, args.output)


if __name__ == "__main__":
    main()
