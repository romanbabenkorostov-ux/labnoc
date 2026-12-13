"""Профили табличных результатов ведомостей 1.5 и 3.3."""
from contextlib import closing
from openpyxl import load_workbook
from .thresholds33 import audit


def inherited(sheet, row, column):
    cell = sheet.cell(row, column)
    if cell.value is not None:
        return cell.value
    for area in sheet.merged_cells.ranges:
        if cell.coordinate in area:
            return sheet.cell(area.min_row, area.min_col).value
    for previous in range(row - 1, 2, -1):
        value = sheet.cell(previous, column).value
        if value is not None:
            return value
    raise ValueError(f"{sheet.title}!{cell.coordinate}: отсутствует параметр")


def workbook24(path, compared):
    with closing(load_workbook(path, data_only=True)) as book:
        for index, sheet in enumerate(book):
            groups = {}
            blocks = (1, 5, 9, 13, 17) if index == 0 else (1,)
            for start in blocks:
                substance = start + (index == 3)
                level = substance + 1
                value = level + 1
                first = 4 if index == 0 else 3
                last = 27 if index == 0 else sheet.max_row
                indicator = sheet.cell(2, start).value if index == 0 else "ИПБС"
                for row in range(first, last + 1):
                    cell = sheet.cell(row, value)
                    concentration = sheet.cell(row, level).value
                    if concentration is None or cell.value is None:
                        raise ValueError(f"Изменилась разметка {sheet.title}!{cell.coordinate}")
                    conditions = [str(inherited(sheet, row, substance)), str(concentration)]
                    if index == 3:
                        conditions.insert(0, str(inherited(sheet, row, 1)))
                    key = (" · ".join(conditions), indicator + ", % от контроля")
                    if key in groups:
                        raise ValueError(f"Повтор условия {key}")
                    rows = [(cell.coordinate, cell.value, sheet.title + " · среднее")]
                    if index == 1 and cell.coordinate in compared:
                        pair = compared[cell.coordinate]
                        rows.append((f"Таблица 1.5.1, строка {pair['table_row']}, столбец {pair['table_column']}",
                                     pair["report"], "Представление результата в отчёте"))
                    groups[key] = rows
            yield f"sheet24-{index + 1}", sheet["A1"].value, groups


def thresholds(path):
    groups = {}
    for entry in audit(path)["records"]:
        sheet = entry["sheet"]
        collection = groups.setdefault(sheet, {})
        label = f"{entry['soil']} · {entry['substance']} · снижение ИПБС {entry['band']}"
        if entry["background"] is not None:
            label += f" · фон {entry['background']} мг/кг"
        collection[label, "Интервал концентраций, мг/кг"] = [
            (entry["cell"], entry["raw"], sheet + " · опубликованный норматив")]
    for index, (sheet, entries) in enumerate(groups.items(), 1):
        yield f"sheet26-{index}", sheet, entries
