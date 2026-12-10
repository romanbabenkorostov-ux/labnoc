"""Адресный реестр интервалов снижения ИПБС в архивной книге 3.3."""
import argparse
import hashlib
import re
from contextlib import closing
from io import BytesIO
from pathlib import Path

from openpyxl import load_workbook

from .inventory import write_json

OXIDES = "ЭБС оксид и нанооксид"
NANO = "ЭБС нано метал. и оксид"
SOILS = "ЭБС нанометалов 3 типа почвы"
COPPER = "ЭБС Cu разных размеров и формы"
# Первый столбец интервалов и количество строк данных в архивном макете.
LAYOUT = {OXIDES: (3, 6), NANO: (3, 6), SOILS: (4, 9), COPPER: (2, 4)}
BANDS = ("< 5 %", "5–10 %", "10–25 %", "> 25 %")


def limits(value):
    """Сохранить открытые края; у диапазона через дефис включение границ не задано."""
    number = r"(\d+(?:[.,]\d+)?)"
    number_value = lambda s: float(s.replace(",", "."))
    bound = re.fullmatch(r"\s*([<>])\s*" + number + r"\s*", value)
    if bound:
        edge = number_value(bound[2])
        return (None, edge) if bound[1] == "<" else (edge, None)
    span = re.fullmatch(r"\s*" + number + r"\s*[-–—]\s*" + number + r"\s*", value)
    if not span:
        raise ValueError(f"Неизвестная запись интервала {value!r}")
    return number_value(span[1]), number_value(span[2])


def audit(path):
    return audit_bytes(path.read_bytes(), path.name)


def audit_bytes(source, filename):
    records, discontinuities, comparisons = [], [], []
    shared = {}
    with closing(load_workbook(BytesIO(source), data_only=True)) as book:
        if set(book.sheetnames) != set(LAYOUT):
            raise ValueError("Проверьте состав листов книги 3.3")
        for title, (first, count) in LAYOUT.items():
            sheet = book[title]
            if sheet.max_row != count + 3 or sheet.max_column != first + 3:
                raise ValueError(f"Изменилась разметка листа {title}")
            for row in range(4, count + 4):
                substance = sheet.cell(row, 2 if title == SOILS else 1)
                soil_cell = sheet["A1"]
                soil = "Чернозем обыкновенный"
                if title == SOILS:
                    soil_cell = sheet.cell(row, 1)
                    if soil_cell.value is None:
                        region, = [r for r in sheet.merged_cells.ranges if soil_cell.coordinate in r]
                        soil_cell = sheet.cell(region.min_row, region.min_col)
                    soil = soil_cell.value
                elif "чернозем" not in soil_cell.value.lower():
                    raise ValueError(f"Проверьте среду в {title}!A1")
                background = sheet.cell(row, first - 1) if title != COPPER else None
                previous = None
                for index, expected in enumerate(BANDS):
                    header = sheet.cell(3, first + index)
                    cell = sheet.cell(row, first + index)
                    if header.value != expected or not isinstance(cell.value, str):
                        raise ValueError(f"Проверьте класс или интервал в {title}!{cell.coordinate}")
                    low, high = limits(cell.value)
                    entry = dict(sheet=title, cell=cell.coordinate, raw=cell.value, lower=low, upper=high,
                                 unit="мг/кг", band=expected, band_cell=header.coordinate,
                                 substance=substance.value, substance_cell=substance.coordinate,
                                 soil=soil, soil_cell=soil_cell.coordinate,
                                 background=background.value if background else None,
                                 background_cell=background.coordinate if background else None)
                    records.append(entry)
                    if previous and previous["upper"] != low:
                        discontinuities.append([previous, entry])
                    previous = entry
                    # Только явно повторённые в этой книге условия для наноформ.
                    label = substance.value
                    if title == OXIDES and label.endswith(" наночастицы"):
                        label = label.removesuffix(" наночастицы")
                    elif title not in (NANO, SOILS):
                        continue
                    key = (soil.casefold(), label, entry["background"], expected)
                    if key in shared:
                        other = shared[key]
                        comparisons.append(dict(first=[other["sheet"], other["cell"]],
                                                second=[title, cell.coordinate],
                                                equal=(low, high) == (other["lower"], other["upper"])))
                    else:
                        shared[key] = entry
    return dict(file=filename, sha256=hashlib.sha256(source).hexdigest(),
                records=records, discontinuities=discontinuities, comparisons=comparisons)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.suffix.lower() != ".json":
        parser.error("Укажите отдельный выходной файл JSON")
    write_json(args.output, audit(args.workbook))
