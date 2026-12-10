"""Сверка выпущенной карточки и встроенного XLSX с двумя первоисточниками."""
import base64
import hashlib
from contextlib import closing
from io import BytesIO
from pathlib import Path
import unittest
from zipfile import ZipFile
from xml.etree import ElementTree

from labnoc.inventory import WORD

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
            source_rows = compare(book, report)
            for p in source_rows:
                self.assertTrue(p["equal"])
                expected[p["cell"]] = (p["metal"], p["form"], p["level"], p["excel"],
                                       p["sheet"], p["cell"], p["block"], p["table_row"],
                                       p["table_column"], 1 if p["form"] == "оксид" else 2)
            self.assertEqual(len(expected), 18)
            header, *rows = wb["Наблюдения"].values
            self.assertEqual(list(header), table.rows[0])
            self.assertEqual(len(rows), 18)
            for xlsx, text in zip(rows, table.rows[1:1+len(rows)], strict=True):
                self.assertEqual(xlsx, expected.pop(xlsx[5]))
                self.assertEqual(float(text[3]), xlsx[3])
                self.assertEqual(text[:3] + text[4:], [str(v) for v in xlsx[:3] + xlsx[4:]])
            self.assertFalse(expected)
            source = {p["cell"]: p for p in source_rows}
            with ZipFile(report) as archive:
                body = ElementTree.fromstring(archive.read("word/document.xml")).find(WORD + "body")
            self.assertIn("Формула таблицы 1.5.2", meta)
            header, *ratios = wb["Коэффициенты"].values
            self.assertEqual(len(ratios), 9)
            remaining = table.rows[1+len(rows):]
            self.assertEqual(remaining[0], list(header))
            seen = set()
            for row, html_row in zip(ratios, remaining[1:], strict=True):
                metal, level, sheet, mc, micro, nc, nano, calc, published, block, r, c = row
                for cell, value, form in ((mc, micro, "оксид"), (nc, nano, "нанооксид")):
                    p = source[cell]
                    self.assertEqual((metal, level, sheet, value, form),
                                     (p["metal"], p["level"], p["sheet"], p["excel"], p["form"]))
                self.assertEqual(calc, (100-nano)/(100-micro))
                word_rows = body[block-1].findall(WORD+"tr")
                def cell_text(row_num, col_num):
                    cell = word_rows[row_num-1].findall(WORD+"tc")[col_num-1]
                    return "".join(n.text or "" for n in cell.iter(WORD+"t")).strip()
                self.assertEqual(cell_text(r, 1), metal+"O")
                self.assertEqual(cell_text(1, c), level)
                self.assertEqual(float(cell_text(r, c).replace(",", ".")), published)
                self.assertEqual(round(calc, 1), published)
                for value, displayed in zip(row, html_row, strict=True):
                    self.assertEqual(value, float(displayed) if isinstance(value, (int, float)) else displayed)
                seen.add((metal, level))
            self.assertEqual(len(seen), 9)



if __name__ == "__main__":
    unittest.main()
