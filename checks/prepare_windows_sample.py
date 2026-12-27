"""Подготовить каталог примера для обоих вариантов одной сборки."""
import shutil
import sys
import sqlite3
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from openpyxl import load_workbook
from checks.verify_work_order import example

def prepare(output):
    output.mkdir()
    for name in ("methods.xlsx", "methods.md", "methods.html"):
        shutil.copyfile(Path("docs") / name, output / name)
    delivery = Path(__file__).resolve().parents[1] / "delivery" / "2026-12-26"
    shutil.copytree(delivery / "sample" / "education", output / "education")
    shutil.copyfile(delivery / "ЛабНОЦ_Выберите_маршрут_обучения.html", output.parent / "ЛабНОЦ_Выберите_маршрут_обучения.html")
    shutil.copyfile("local/science-sample.sqlite", output / "demo.sqlite")
    from labnoc import ipbs_card
    from labnoc.portable_html import pack
    from labnoc.provenance import export_revision
    with closing(sqlite3.connect(output/"demo.sqlite")) as db:
        rev,=db.execute("SELECT id FROM revision ORDER BY ordinal DESC LIMIT 1").fetchone()
    document=export_revision(output/"demo.sqlite",rev)
    html=ipbs_card.render(document).removesuffix("</html>")
    catalog=output/"catalog"
    catalog.mkdir()
    (catalog/"ipbs.html").write_bytes(pack(html,"ipbs.html","ИПБС 2024 · таблица 1.5.1",
                                           document["sources"],[]))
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
        "В разделе «Принятые результаты» появятся пять учебных строк. demo.kmz содержит учебный документ KML. Инструкция по методикам — methods.md, демоданные и бланк — methods.xlsx, просмотр — methods.html.\n",
        "utf-8-sig")

if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
