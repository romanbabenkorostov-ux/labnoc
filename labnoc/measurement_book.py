"""Структура обменной книги опыта и типизация результатов."""
import argparse
from contextlib import closing
from pathlib import Path

from openpyxl import load_workbook

PASSPORT = "Паспорт и роли"
VARIANTS = "Сущность-варианты"
SOIL = "Среда-почва"
REACTION = "Реакция-замеры"
HEADERS = ("Элемент", "Вариант", "Среда", "Показатель", "Вид значения",
           "Повторность", "Агрегация", "Число наблюдений", "Значение / ключ", "Единица")
KINDS = ("единичный замер", "повторность", "агрегат", "норматив", "опубликованное значение")


def create(book, title, variants, environments, roles=()):
    info = book.create_sheet(PASSPORT)
    info.append(("Поле", "Значение"))
    info.append(("Опыт", title))
    for role, name in roles:
        info.append((role, name))
    if info.max_row == 2:
        info.append(("Роли", "Сведения отсутствуют"))
    for name, labels in ((VARIANTS, variants), (SOIL, environments)):
        sheet = book.create_sheet(name)
        sheet.append(("Обозначение",))
        for label in dict.fromkeys(labels):
            sheet.append((label,))
    sheet = book.create_sheet(REACTION)
    sheet.append((*HEADERS, "Источник / адрес"))
    sheet.freeze_panes = "E2"
    for column, width in zip("ABCDEFGHIJ", (42, 34, 30, 34, 24, 16, 24, 20, 42, 20)):
        sheet.column_dimensions[column].width = width
    return sheet


def validate(book):
    missing = [s for s in (PASSPORT, VARIANTS, SOIL, REACTION) if s not in book.sheetnames]
    if missing:
        raise ValueError("Отсутствуют обязательные листы: " + ", ".join(missing))
    variants, environments = ({r[0] for r in book[s].iter_rows(min_row=2, values_only=True) if r[0] is not None}
                              for s in (VARIANTS, SOIL))
    if not book[PASSPORT]["B2"].value:
        raise ValueError(f"{PASSPORT}!B2: укажите опыт")
    seen = set()
    dimensions = {}
    count = 0
    for sheet in book:
        if sheet.title != REACTION and not sheet.title.startswith(REACTION + "-"):
            continue
        if tuple(c.value for c in sheet[1][:len(HEADERS)]) != HEADERS:
            raise ValueError(f"{sheet.title}!A1: изменены заголовки измерений")
        for number, row in enumerate(sheet.iter_rows(min_row=2, max_col=len(HEADERS) + 1, values_only=True), 2):
            if all(v is None for v in row):
                continue
            element, variant, soil, indicator, kind, repeat, method, size, value, unit, source = row
            location = f"{sheet.title}!A{number}"
            if not element or variant not in variants or soil not in environments or not indicator or value is None:
                raise ValueError(f"{location}: проверьте элемент, вариант, среду, показатель и значение")
            dims = (variant, soil, indicator, unit)
            if dimensions.setdefault(element, dims) != dims:
                raise ValueError(f"{location}: условия или показатель элемента различаются")
            if kind not in KINDS:
                raise ValueError(f"{location}: требуется явный вид значения")
            if kind == "повторность":
                if type(repeat) is not int or repeat < 1:
                    raise ValueError(f"{location}: требуется положительный номер повторности")
            elif repeat is not None:
                raise ValueError(f"{location}: номер повторности применим только к повторности")
            if kind == "агрегат":
                if not isinstance(method, str) or not method.strip() or (size is not None and
                        (type(size) is not int or size < 1)):
                    raise ValueError(f"{location}: укажите способ агрегации и, если известно, положительное n")
            elif method is not None or size is not None:
                raise ValueError(f"{location}: параметры агрегации применимы только к агрегату")
            origin = source if kind == "опубликованное значение" else None
            key = (element, kind, repeat, method, origin)
            if key in seen:
                raise ValueError(f"{location}: повтор записи элемента")
            seen.add(key)
            count += 1
    return count


def attach_data(book, title, records, roles=()):
    rows = list(records)
    sheet = create(book, title, (r[1] for r in rows), (r[2] for r in rows), roles)
    for row in rows:
        sheet.append(row)
    validate(book)


def check_file(path):
    if path.suffix.lower() == ".xls":
        import xlrd
        from openpyxl import Workbook

        source = xlrd.open_workbook(str(path), on_demand=True)
        try:
            with closing(Workbook()) as book:
                book.remove(book.active)
                for name in source.sheet_names():
                    if name not in (PASSPORT, VARIANTS, SOIL, REACTION) and not name.startswith(REACTION + "-"):
                        continue
                    sheet = book.create_sheet(name)
                    original = source.sheet_by_name(name)
                    for index in range(original.nrows):
                        values = []
                        for cell in original.row(index):
                            value = cell.value
                            if cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                                value = None
                            elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                                value = bool(value)
                            elif cell.ctype == xlrd.XL_CELL_NUMBER and value.is_integer():
                                value = int(value)
                            elif cell.ctype == xlrd.XL_CELL_ERROR:
                                raise ValueError(f"{name}, строка {index + 1}: ошибка Excel")
                            values.append(value)
                        sheet.append(values)
                return validate(book)
        finally:
            source.release_resources()
    if path.suffix.lower() not in (".xlsx", ".xlsm"):
        raise ValueError("Откройте в Excel и сохраните копию в формате .xlsx")
    with closing(load_workbook(path, read_only=True)) as book:
        return validate(book)


def order_rows(identifier, draft, snapshot, planned):
    criteria = draft["criteria"]
    plan = snapshot["work_plan"]
    return [(variant, variant, criteria["environment"], criteria["indicator"], "повторность",
             repeat, None, None, key, plan["unit"]) for key, variant, repeat in planned]


def attach_order(book, identifier, draft, snapshot, planned):
    rows = order_rows(identifier, draft, snapshot, planned)
    sheet = create(book, identifier, (r[1] for r in rows), [draft["criteria"]["environment"]],
                   ((a["role"], a["full_name"]) for a in snapshot["assignments"]))
    for row in rows:
        sheet.append(row)
    validate(book)


def verify_order(book, identifier, draft, snapshot, planned):
    validate(book)
    expected = set(order_rows(identifier, draft, snapshot, planned))
    actual = {tuple(row) for sheet in book if sheet.title == REACTION or sheet.title.startswith(REACTION + "-")
              for row in sheet.iter_rows(min_row=2, max_col=len(HEADERS), values_only=True) if any(v is not None for v in row)}
    if actual != expected:
        raise ValueError("Реакция-замеры: состав измерений отличается от выданного плана")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    path = parser.parse_args().workbook
    print(f"Проверено записей: {check_file(path)}")
