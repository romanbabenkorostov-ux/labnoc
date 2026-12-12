"""Проверка повторного импорта строки HTML и отката неполного комплекта."""
import base64
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from labnoc.portable_html import pack, register_html, sha


class PortableHtml(unittest.TestCase):
    def test_import_and_rollback(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "archive.sqlite"
            card = root / "card.html"
            raw = pack("<body><table><tr><td>22.5</td></tr></table>",card.name,"Фосфор",[],[])
            card.write_bytes(raw)
            first = register_html(db,card)
            self.assertEqual(register_html(db,card), first)
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute("SELECT cells FROM html_table_row").fetchall(), [('["22.5"]',)])
            entries = []
            anchors = []
            for name,data in (("other.html",pack("<body>Вариант", "other.html","Вариант",[],[])),
                              ("bad.html",b"bad data")):
                digest = sha(data)
                entries.append({"filename":name,"sha256":digest,"lab:kind":"card"})
                encoded = base64.b64encode(data).decode()
                anchors.append(f'<a download="{name}" data-member="{digest}" href="data:text/html;base64,{encoded}">Скачать</a>')
            bundle = root / "bundle.html"
            bundle.write_bytes(pack("<body>"+"".join(anchors),bundle.name,"Комплект",[],[],entries))
            with self.assertRaises(ValueError):
                register_html(db,bundle)
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute("SELECT id FROM html_package").fetchall(), [(first,)])
