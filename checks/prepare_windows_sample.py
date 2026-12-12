"""Подготовить каталог примера для обоих вариантов одной сборки."""
import shutil
import sys
from pathlib import Path
from zipfile import ZipFile

from openpyxl import load_workbook
from checks.verify_work_order import example

def prepare(output):
    output.mkdir()
    shutil.copyfile("local/science-sample.sqlite", output / "demo.sqlite")
    issued = output / "assignment.xlsx"
    example(output, issued, hypothesis="Учебный пример возврата")
    wb = load_workbook(issued)
    try:
        for i in range(2, 7):
            wb["Результаты"].cell(i, 4).value = i - 2
        wb.save(output / "results.xlsx")
    finally:
        wb.close()
    with ZipFile(output / "demo.kmz", "w") as archive:
        archive.writestr("doc.kml", '<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>Учебная карта</name></Document></kml>'.encode())
    (output / "start.txt").write_text(
        "Скопируйте всю папку примера в свой рабочий каталог. Откройте demo.sqlite из этой копии. "
        "Найдите Cu, выберите строку и выпустите HTML. Примите results.xlsx. "
        "В разделе «Принятые результаты» появятся пять учебных строк. demo.kmz содержит учебный документ KML.\n",
        "utf-8-sig")

if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
