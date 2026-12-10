"""Проверка формата задания и совместимости старых книг."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from openpyxl import load_workbook
from rdflib import Graph, RDF, URIRef

from checks.verify_work_order import example
from labnoc import order_return, work_order, work_profile


class WorkProfile(unittest.TestCase):
    def test_roundtrip(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "example.xlsx"
            db, draft, design, order = example(root, out)
            with closing(load_workbook(out)) as book:
                sheet = book["ODSES"]
                self.assertEqual(sheet.sheet_state, "hidden")
                content = "".join(cell.value for cell, in list(sheet.rows)[1:])
                data = json.loads(content)
                graph = Graph().parse(data=content, format="json-ld")
                self.assertEqual(len(set(graph.subjects(RDF.type, URIRef("urn:labnoc:work-order:v1:PlannedRow")))), 5)
                self.assertEqual(data["lab:design"]["id"], "urn:sha256:" + design)
                self.assertEqual({r["id"][9:] for r in data["lab:rows"]},
                                 {r[0] for r in list(book["Результаты"].values)[1:]})
                for n in range(2, 7):
                    book["Результаты"][f"D{n}"] = n
                sheet["A2"] = "{}"
                book.save(out)
                with self.assertRaisesRegex(ValueError, "ODSES!A2"):
                    order_return.receive(db, out)
                del book["ODSES"]
                book.save(out)
                with self.assertRaisesRegex(ValueError, "ODSES!A1"):
                    order_return.receive(db, out)
            # У ранее выданного задания формат 0. Повторный выпуск сохраняет его формат.
            with closing(sqlite3.connect(db)) as conn:
                conn.execute("UPDATE work_order SET profile_version=0 WHERE id=?", (order,))
                conn.commit()
            legacy = root / "legacy.xlsx"
            work_order.issue(db, draft, design, legacy)
            with closing(load_workbook(legacy)) as book:
                self.assertNotIn("ODSES", book.sheetnames)
            self.assertEqual(order_return.read_receipt(db, order_return.receive(db, out))["order_id"], order)

    def test_long_payload(self):
        from openpyxl import Workbook
        payload = {"lab:description": "почва " * 12000}
        with closing(Workbook()) as book:
            work_profile.write(book, payload)
            self.assertGreater(book["ODSES"].max_row, 3)
            work_profile.verify(book, payload)
            book["ODSES"]["A3"] = "другая редакция"
            with self.assertRaisesRegex(ValueError, "ODSES!A3"):
                work_profile.verify(book, payload)


if __name__ == "__main__":
    unittest.main()
