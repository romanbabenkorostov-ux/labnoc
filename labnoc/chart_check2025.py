"""Сверка числовых рядов восьми рисунков отчёта 2025 года с Лист1."""
import argparse
import hashlib
from contextlib import closing
from math import isclose
from pathlib import Path
from statistics import mean
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from openpyxl import load_workbook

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


def compare(book_path, report):
    records = []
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
                    series = ET.fromstring(archive.read(member)).findall(".//" + CHART + "ser")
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
                                sheet=sheet.title, cells=[c.coordinate for c in cells],
                                values=[c.value for c in cells], chart_raw=vals[idx],
                                calculated=calculated, difference=calculated-published,
                                equal=isclose(calculated, published, rel_tol=0, abs_tol=1e-10)))
    sources = {}
    for path in (book_path, report):
        with path.open("rb") as stream:
            sources[path.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return dict(sources=sources, records=records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("workbook", "report", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write_json(args.output, compare(args.workbook, args.report))
