"""Переход с заполненного архива 0009 через штатный приём возврата."""
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from alembic import command
from openpyxl import load_workbook
from sqlalchemy.exc import IntegrityError

from checks.verify_work_order import example
from labnoc.order_return import read_receipt, receive


class ArchiveUpgrade(unittest.TestCase):
    def test_return_migrates_or_rolls_back(self):
        old = "0009_conclusions"
        upgrade = command.upgrade
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            book = root / "returned.xlsx"
            # Создаём архив настоящими миграциями до предыдущей версии.
            with patch.object(command, "upgrade", side_effect=lambda config, target: upgrade(config, old)):
                db, _, _, _ = example(root, book)
                with closing(load_workbook(book)) as wb:
                    for n in range(2, 7):
                        wb["Результаты"].cell(n, 4).value = n
                    wb.save(book)
                original = receive(db, book)
            first = read_receipt(db, original)
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute("SELECT version_num FROM alembic_version").fetchone(), (old,))
                conn.execute("""CREATE TRIGGER test_failure BEFORE INSERT ON returned_row
                                WHEN NEW.row_number=4 BEGIN SELECT RAISE(ABORT,'test row 4'); END""")
                conn.commit()
            with closing(load_workbook(book)) as wb:
                wb["Результаты"]["D6"] = 17
                wb.save(book)
            with self.assertRaisesRegex(IntegrityError, "test row 4"):
                receive(db, book, original)
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute("SELECT version_num FROM alembic_version").fetchone(), (old,))
                self.assertFalse(conn.execute("SELECT name FROM sqlite_master WHERE name='pilot_source'").fetchall())
                self.assertEqual(conn.execute("SELECT count(*) FROM order_return").fetchone(), (1,))
                self.assertEqual(conn.execute("SELECT count(*) FROM returned_row").fetchone(), (5,))
                conn.execute("DROP TRIGGER test_failure")
                conn.commit()
            second = receive(db, book, original)
            self.assertEqual(receive(db, book, original), second)
            self.assertEqual(read_receipt(db, original), first)
            corrected = read_receipt(db, second)
            self.assertEqual(corrected["previous"], original)
            for receipt, value in ((first, 6), (corrected, 17)):
                row = receipt["results"][-1]
                self.assertEqual((row["cell"], row["value"]), ("Результаты!D6", value))
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute("SELECT version_num FROM alembic_version").fetchone(),
                                 ("0017_equipment_registry",))
                self.assertEqual(conn.execute("SELECT count(*) FROM order_return").fetchone(), (2,))
                self.assertEqual(conn.execute("SELECT count(*) FROM returned_row").fetchone(), (10,))
                self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])


if __name__ == "__main__":
    unittest.main()
