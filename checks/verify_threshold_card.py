"""Проверка четырёх разделов HTML и вложенной копии книги 3.3."""
from base64 import b64decode
from contextlib import closing
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import unittest

from openpyxl import load_workbook

from checks.verify_card_workbooks import DownloadLinks
from labnoc.thresholds33 import LAYOUT, NANO, OXIDES


class ThresholdTable(DownloadLinks):
    def __init__(self):
        super().__init__()
        self.heading = False
        self.raw = False
        self.sheet = ""
        self.values = {}
        self.flagged = set()

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        values = dict(attrs)
        if tag == "h2":
            self.heading = True
            self.sheet = ""
        if tag == "td" and "data-cell" in values:
            self.key = self.sheet, values["data-cell"]
            if values["class"] == "review":
                self.flagged.add(self.key)
        if tag == "span" and values.get("class") == "raw":
            self.raw = True
            if self.key in self.values:
                raise AssertionError("Повтор адреса в карточке")
            self.values[self.key] = ""

    def handle_data(self, data):
        if self.heading:
            self.sheet += data
        if self.raw:
            self.values[self.key] += data

    def handle_endtag(self, tag):
        if tag == "h2":
            self.heading = False
        if tag == "span":
            self.raw = False


class ThresholdCard(unittest.TestCase):
    def test_published_card(self):
        source, = Path("опыты").glob("данные 3*.xlsx")
        page = Path("local/cards/thresholds-3.3.html").read_text(encoding="utf-8")
        table = ThresholdTable()
        table.feed(page)
        (name, href), = table.files
        self.assertEqual(name, "thresholds-3.3.xlsx")
        content = b64decode(href.split(";base64,", 1)[1], validate=True)
        marked = {(OXIDES, "C9"), (OXIDES, "D9"), (NANO, "C9")}
        self.assertEqual(table.flagged, marked)
        with closing(load_workbook(source)) as archive, closing(load_workbook(BytesIO(content))) as wb:
            self.assertEqual(wb.sheetnames, ["Сверка", *archive.sheetnames])
            digest = sha256(source.read_bytes()).hexdigest()
            self.assertIn(digest, page)
            self.assertEqual(wb["Сверка"]["B2"].value, digest)
            self.assertEqual([wb["Сверка"][c].value for c in ("B3", "B4")], [24, 23])
            for title, (start, count) in LAYOUT.items():
                sheet = archive[title]
                for row in sheet:
                    for cell in row:
                        exported = wb[title][cell.coordinate]
                        self.assertEqual(exported.value, cell.value)
                        self.assertEqual(exported.comment is not None, (title, cell.coordinate) in marked)
                for row in sheet.iter_rows(min_row=4, max_row=3+count, min_col=start, max_col=start+3):
                    for cell in row:
                        self.assertEqual(table.values.pop((title, cell.coordinate)), cell.value)
            self.assertFalse(table.values)
            self.assertIn(NANO+"!C9", wb[OXIDES]["C9"].comment.text)
            self.assertIn(OXIDES+"!C9", wb[NANO]["C9"].comment.text)


if __name__ == "__main__":
    unittest.main()
