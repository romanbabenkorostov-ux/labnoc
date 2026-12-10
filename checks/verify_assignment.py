"""Проверка черновика задания на временной копии рабочего архива."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from openpyxl import load_workbook

from labnoc import assignment, search


class Draft(unittest.TestCase):
    def test_from_saved_search(self):
        with TemporaryDirectory() as tmp:
            db = Path(tmp) / "archive.sqlite"
            source = Path("local/archive.sqlite").resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(source, uri=True)) as src, closing(sqlite3.connect(db)) as dst:
                src.backup(dst)
            hit = search.search(db, "Cu", "Чернозём обыкновенный", "ИПБС")
            empty = search.search(db, "Cu", "Бурая лесная почва", "ИПБС", form="нанооксид", level="3 фона")
            with self.assertRaises(ValueError):
                assignment.create(db, hit["id"])
            with self.assertRaises(ValueError):
                assignment.create(db, "unknown")
            with ThreadPoolExecutor(max_workers=2) as pool:
                ids = list(pool.map(lambda _: assignment.create(db, empty["id"]), range(2)))
            self.assertEqual(ids[0], ids[1])
            draft = assignment.read(db, ids[0])
            self.assertEqual(draft["criteria"], empty["criteria"])
            self.assertEqual(draft["revision"], empty["revision"])
            self.assertEqual(draft["search_id"], empty["id"])
            out = Path(tmp) / "draft.xlsx"
            assignment.workbook(draft, out)
            with closing(load_workbook(out)) as book:
                fields = dict(book.active.values)
                self.assertEqual(fields["Идентификатор черновика"], ids[0])
                self.assertEqual(fields["Редакция ряда"], empty["revision"])
                self.assertEqual(fields["Среда"], "Бурая лесная почва")
                self.assertIsNone(fields["Исполнитель"])
                self.assertIsNone(fields["Повторности"])
            before = out.read_bytes()
            with self.assertRaises(FileExistsError):
                assignment.workbook(draft, out)
            self.assertEqual(before, out.read_bytes())


if __name__ == "__main__":
    unittest.main()
