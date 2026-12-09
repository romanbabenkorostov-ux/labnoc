"""Сверка встроенного XLSX с локальным архивом ЛабНОЦ 2025 года."""
import base64
import hashlib
from contextlib import closing
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
import unittest

from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries


class DownloadLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.files = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "a" and "download" in values:
            self.files.append((values["download"], values["href"]))


class ArchiveWorkbook(unittest.TestCase):
    def test_published_cards(self):
        path = Path("опыты/ЛабНОЦ 2025 данные2026-10-29.xlsx")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        with closing(load_workbook(path, data_only=True)) as source:
            for slug, ranges in (("large", ["A2:G20", "A23:D29", "H2:N20", "H23:K29"]),
                                 ("small", ["O2:T14", "O23:R27"])):
                with self.subTest(slug=slug):
                    html = Path(f"local/cards/2025-{slug}.html").read_text(encoding="utf-8")
                    links = DownloadLinks()
                    links.feed(html)
                    self.assertEqual(len(links.files), 1)
                    name, href = links.files[0]
                    self.assertEqual(name, f"2025-{slug}.xlsx")
                    payload = base64.b64decode(href.split(";base64,", 1)[1], validate=True)
                    with closing(load_workbook(BytesIO(payload))) as result:
                        info, sheet = result.worksheets
                        self.assertEqual(info["B3"].value, digest)
                        self.assertIn(info["B5"].value, html)
                        self.assertEqual([r[1] for r in list(info.values)[6:]],
                                         [f"Лист1!{r}" for r in ranges])
                        addresses = set()
                        for bounds in ranges:
                            left, top, right, bottom = range_boundaries(bounds)
                            for row in source["Лист1"].iter_rows(min_row=top, max_row=bottom,
                                                                min_col=left, max_col=right):
                                for cell in row:
                                    coord = cell.coordinate
                                    addresses.add(coord)
                                    self.assertIn(f'title="{coord}"', html)
                                    actual = sheet[coord]
                                    self.assertEqual(actual.value, cell.value, coord)
                                    self.assertEqual(actual.data_type, cell.data_type, coord)
                                    self.assertEqual(actual.number_format, cell.number_format, coord)
                        self.assertFalse(any(c.value is not None and c.coordinate not in addresses
                                             for row in sheet for c in row))


if __name__ == "__main__":
    unittest.main()
