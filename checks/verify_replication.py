"""Приём задания с вложенными лабораторными определениями и независимыми пробами."""
import json
import sqlite3
from sqlalchemy.exc import IntegrityError
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import load_workbook
from checks.verify_work_order import example
from labnoc import design, measurement_book as mb, order_return, work_order, work_profile


def replication_example(root):
    db, draft, old, _ = example(root, root/"old.xlsx")
    form = root/"design.json"
    data = json.loads(form.read_text("utf8"))
    entries = [dict(kind="параллельное определение", number=n, sample=f"S{i}", series="A",
                    unit=f"P{i}", portion=f"H{n}") for i in (1, 2) for n in (1, 2, 3)]
    entries.append(dict(kind="единичный замер", sample="S3", unit="P3"))
    entries.extend(dict(kind="повторное измерение", point="T1", series="B", number=n) for n in (1,2))
    data["work_plan"]["variants"] = [dict(name="Контроль", determinations=entries)]
    form.write_text(json.dumps(data, ensure_ascii=False), "utf8")
    revision = design.register(db, form, "Оператор", "Учебная матрица", old)
    output = root/"return.xlsx"
    work_order.issue(db, draft, revision, output)
    return db, output, entries


class Replication(unittest.TestCase):
    def test_roundtrip(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db, output, entries = replication_example(root)
            with closing(load_workbook(output)) as book:
                self.assertEqual(mb.validate(book), 9)
                self.assertEqual(work_profile.read(book)["lab:rows"][3]["lab:determination"]["lab:sample"], "S2")
                book['Результаты']['E10'] = 'Последнее измерение не выполнено'
                for i in range(2, 10):
                    book["Результаты"].cell(i, 4, i)
                book.save(output)
            receipt = order_return.receive(db, output)
            rows = order_return.read_receipt(db, receipt)["results"]
            self.assertEqual([r["determination"] for r in rows], entries)
            summary = order_return.read_receipt(db, receipt)["replication"]["Контроль"]
            self.assertEqual(summary["planned"]["experimental_units"], 3)
            self.assertEqual(summary["received"]["determinations"], 8)
            self.assertEqual([g["count"] for g in summary["received"]["parallel_series"]], [3,3,1])
            self.assertEqual(order_return.receive(db, output), receipt)
            with closing(load_workbook(output)) as book:
                book["Результаты"]["D10"] = 0
                book["Результаты"]["E10"] = "Повторный замер"
                book.save(output)
            with closing(sqlite3.connect(db)) as conn:
                conn.execute("""CREATE TRIGGER stop_midway BEFORE INSERT ON returned_row
                                WHEN NEW.row_number=6 BEGIN SELECT RAISE(ABORT,'test failure'); END""")
                with self.assertRaisesRegex(IntegrityError, "test failure"):
                    order_return.receive(db, output, previous=receipt)
                self.assertEqual(conn.execute("SELECT id FROM order_return").fetchall(), [(receipt,)])
                self.assertEqual(conn.execute("SELECT count(*) FROM returned_row").fetchone(), (9,))
                conn.execute("DROP TRIGGER stop_midway")
            updated = order_return.receive(db, output, previous=receipt)
            correction = order_return.read_receipt(db, updated)
            self.assertEqual(correction["previous"], receipt)
            self.assertEqual(correction["results"][-1]["value"], 0)
            self.assertEqual(correction["results"][-1]["determination"], entries[-1])
            self.assertEqual(correction["replication"]["Контроль"]["received"]["determinations"], 9)
            self.assertEqual(order_return.read_receipt(db, receipt)["results"], rows)

    def test_parallel_scope(self):
        entries = [dict(kind="техническая повторность", number=1, sample="S", series="A")]
        mb.validate_plan("Контроль", 1, entries)
        with self.assertRaisesRegex(ValueError, "повтор записи"):
            mb.validate_plan("Контроль", 2, [*entries, dict(entries[0], kind="параллельное определение")])
        with self.assertRaisesRegex(ValueError, "пробу и серию"):
            mb.validate_plan("Контроль", 1, [dict(kind="техническая повторность", number=1)])
        with self.assertRaisesRegex(ValueError, "опытную единицу"):
            mb.validate_plan("Контроль", 1, [dict(kind="повторность опыта", number=1)])
