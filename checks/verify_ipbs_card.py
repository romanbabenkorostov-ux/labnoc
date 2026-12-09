"""Сверка выпущенной карточки и встроенного XLSX с двумя первоисточниками."""
import base64
import hashlib
from contextlib import closing
from io import BytesIO
from pathlib import Path
import unittest

from openpyxl import load_workbook

from checks.verify_card_workbooks import DownloadLinks
from labnoc.check_ipbs import compare


class CardTable(DownloadLinks):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.cell = None

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th"):
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self.rows[-1].append("".join(self.cell))
            self.cell = None


class PublishedCard(unittest.TestCase):
    def test_two_sources(self):
        html = Path("local/cards/ipbs-1.5.1.html").read_text(encoding="utf-8")
        table = CardTable()
        table.feed(html)
        (name, href), = table.files
        self.assertEqual(name, "ipbs-1.5.1.xlsx")
        content = base64.b64decode(href.split(";base64,", 1)[1], validate=True)
        with closing(load_workbook(BytesIO(content))) as wb:
            meta = dict(wb["Паспорт"].values)
            self.assertIn(meta["Редакция ряда"], html)
            book, report = (Path("опыты") / meta["Источник " + key] for key in ("Excel", "Word"))
            for key, path in (("Excel", book), ("Word", report)):
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                self.assertEqual(meta["SHA-256 " + key], digest)
                self.assertIn(digest, html)
            expected = {}
            for p in compare(book, report):
                self.assertTrue(p["equal"])
                expected[p["cell"]] = (p["metal"], p["form"], p["level"], p["excel"],
                                       p["sheet"], p["cell"], p["block"], p["table_row"],
                                       p["table_column"], 1 if p["form"] == "оксид" else 2)
            self.assertEqual(len(expected), 18)
            header, *rows = wb["Наблюдения"].values
            self.assertEqual(list(header), table.rows[0])
            self.assertEqual(len(rows), 18)
            for xlsx, text in zip(rows, table.rows[1:], strict=True):
                self.assertEqual(xlsx, expected.pop(xlsx[5]))
                self.assertEqual(float(text[3]), xlsx[3])
                self.assertEqual(text[:3] + text[4:], [str(v) for v in xlsx[:3] + xlsx[4:]])
            self.assertFalse(expected)


if __name__ == "__main__":
    unittest.main()
