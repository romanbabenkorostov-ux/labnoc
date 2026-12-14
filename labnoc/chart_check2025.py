"""Сверка числовых рядов восьми рисунков отчёта 2025 года с Лист1."""
import argparse
import hashlib
from contextlib import closing
from math import isclose
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import unquote
from statistics import mean
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter, range_boundaries

from .inventory import WORD, write_json
from .report_index import CAPTION, text

CHART = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
# Смещение от колонки варианта, строка заголовка, исходное обозначение.
PANELS = (
    ((1, 23, "N,%"), (5, 2, "Минеральный азот")),
    ((1, 2, "Нитратный азот, мг/кг"), (2, 2, "Аммонийный азот, мг/кг")),
    ((2, 23, "P2O5,%"), (3, 2, "Подвижный фосфор, мг/кг")),
    ((3, 23, "K2O,%"), (4, 2, "Подвижный калий, мг/кг")),
)


def points(series, field):
    return {int(pt.attrib["idx"]): pt.findtext(CHART + "v")
            for pt in series.find(CHART + field).iter(CHART + "pt")}


def linked_book(archive, member, chart_root):
    external = chart_root.find(CHART + "externalData")
    if external is None:
        return None
    part = PurePosixPath(member)
    links = ET.fromstring(archive.read(str(part.parent / "_rels" / (part.name + ".rels"))))
    link, = [e for e in links if e.get("Id") == external.get(REL + "id")]
    return dict(name=PureWindowsPath(unquote(link.attrib["Target"])).name,
                target=link.attrib["Target"], mode=link.get("TargetMode", "Internal"))


def linked_cells(series, count, field="val"):
    formula = series.findtext(f"{CHART}{field}/*/{CHART}f")
    if not formula:
        return [None] * count
    sheet, address = formula.rsplit("!", 1)
    col, start, end_col, end = range_boundaries(address)
    if col != end_col or end - start + 1 != count:
        raise ValueError(f"Проверьте диапазон значений диаграммы: {formula}")
    return [f"{sheet}!{get_column_letter(col)}{r}" for r in range(start, end + 1)]


def compare(book_path, report):
    records = []
    chart_workbooks = {}
    with ZipFile(report) as archive, closing(load_workbook(book_path, data_only=True)) as book:
        sheet = book["Лист1"]
        links = {e.attrib["Id"]: e.attrib["Target"] for e in ET.fromstring(
            archive.read("word/_rels/document.xml.rels"))}
        body = ET.fromstring(archive.read("word/document.xml")).find(WORD + "body")
        for large, prefix, first in ((True, "2.1.", 28), (False, "2.3.", 8)):
            for offset, panels in enumerate(PANELS):
                number = prefix + str(first + offset)
                block, = [i for i, e in enumerate(body, 1) if e.tag == WORD + "p"
                          and (m := CAPTION.match(text(e))) and m.group(1).lower() == "рисунок"
                          and m.group(2) == number]
                charts = body[block - 2].iter(CHART + "chart")
                for chart, (col, header, label) in zip(charts, panels, strict=True):
                    member = "word/" + links[chart.attrib[REL + "id"]]
                    chart_root = ET.fromstring(archive.read(member))
                    chart_workbooks[member] = linked_book(archive, member, chart_root)
                    series = chart_root.findall(".//" + CHART + "ser")
                    expected = {"НрП": 1, "РП": 8} if large else None
                    if len(series) != (2 if large else 1):
                        raise ValueError(f"Изменён состав диаграммы {member}")
                    for row in series:
                        name = points(row, "tx")[0]
                        base = expected.pop(name) if large else 15
                        if sheet.cell(header, base + col).value != label:
                            raise ValueError(f"Проверьте показатель {label}")
                        cats, vals = points(row, "cat"), points(row, "val")
                        indices = range(6 if large else 4)
                        if set(cats) != set(indices) or set(vals) != set(indices):
                            raise ValueError(f"Проверьте число точек {number}")
                        references = linked_cells(row, len(indices))
                        for idx in indices:
                            variant = cats[idx].strip()
                            variant_label = f"{variant} {name}" if large else variant
                            count = 1 if header == 23 else 3
                            start = header + 1 + count * idx
                            cells = []
                            for n in range(start, start + count):
                                if sheet.cell(n, base).value.strip() != variant_label:
                                    raise ValueError(f"Проверьте вариант {variant_label}, строка {n}")
                                cells.append(sheet.cell(n, base + col))
                            calculated = mean(c.value for c in cells)
                            published = float(vals[idx])
                            records.append(dict(figure=number, caption_block=block, part=member,
                                series=name, point_index=idx, variant=variant, indicator=label,
                                chart_workbook_cell=references[idx], sheet=sheet.title, cells=[c.coordinate for c in cells],
                                values=[c.value for c in cells], chart_raw=vals[idx],
                                calculated=calculated, difference=calculated-published,
                                equal=isclose(calculated, published, rel_tol=0, abs_tol=1e-10)))
    sources = {}
    for path in (book_path, report):
        with path.open("rb") as stream:
            sources[path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return dict(sources=sources, chart_workbooks=chart_workbooks, records=records)


def export_review(data, output):
    with closing(Workbook()) as book:
        sheet = book.active
        sheet.title = "Расхождения"
        sheet.append(("Рисунок", "Блок подписи", "Показатель", "Ряд", "Вариант", "Лист архива",
                      "Ячейки архива", "Расчёт по архиву", "Значение диаграммы", "Разность",
                      "Книга по ссылке Word", "Ячейка по ссылке Word"))
        for row in data["records"]:
            if row["equal"]:
                continue
            linked = data["chart_workbooks"][row["part"]]
            sheet.append((row["figure"], row["caption_block"], row["indicator"], row["series"],
                          row["variant"], row["sheet"], ", ".join(row["cells"]), row["calculated"],
                          float(row["chart_raw"]), row["difference"], linked["name"] if linked else None,
                          row["chart_workbook_cell"]))
        sheet.freeze_panes = "C2"
        sheet.auto_filter.ref = sheet.dimensions
        for col, width in enumerate((13, 16, 29, 29, 20, 16, 21, 21, 23, 16, 26, 29), 1):
            sheet.column_dimensions[get_column_letter(col)].width = width
        for cells in sheet.iter_rows(min_row=2, min_col=8, max_col=10):
            for cell in cells:
                cell.number_format = "0.########"
        passport = book.create_sheet("Паспорт")
        passport.append(("Файл", "SHA-256"))
        for name, digest in data["sources"].items():
            passport.append((name, digest))
        passport.append(("Всего точек", len(data["records"])))
        passport.append(("Расхождений", sum(not row["equal"] for row in data["records"])))
        passport.append(("Разность", "Расчёт по архиву минус значение, сохранённое в диаграмме DOCX."))
        passport.append(("Адрес расчётной ячейки", "Взят из формулы ряда диаграммы. Для сверки формулы ячейки нужна внешняя книга."))
        passport.column_dimensions["A"].width = 55
        passport.column_dimensions["B"].width = 98
        output.parent.mkdir(parents=True, exist_ok=True)
        book.save(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("workbook", "report", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--review-xlsx", type=Path, help="Ведомость расхождений для методиста")
    args = parser.parse_args()
    data = compare(args.workbook, args.report)
    write_json(args.output, data)
    if args.review_xlsx:
        export_review(data, args.review_xlsx)
