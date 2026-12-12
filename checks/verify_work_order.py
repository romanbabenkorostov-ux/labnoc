"""Проверка выпуска по учебному согласованию в изолированной базе."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from contextlib import closing

from openpyxl import load_workbook

from labnoc import assignment, design, search, work_order
from labnoc.provenance import archive_writer


def example(directory, output, *, hypothesis=None):
    db = directory / "demo.sqlite"
    with archive_writer(db):
        pass
    query = search.search(db, "Учебное вещество", "Учебная среда", "Учебный показатель")
    draft = assignment.create(db, query["id"])
    basis = directory / "учебное-согласование.txt"
    basis.write_text("Учебный пример. Контроль — 2 строки; вариант А — 3 строки.", encoding="utf-8")
    evidence = dict(file=basis.name, locator="строка 1")
    plan = dict(draft=draft, method="Учебный метод", unit="усл. ед.", approval=evidence,
                variants=[dict(name="Контроль", repeats=2), dict(name="Вариант А", repeats=3)])
    form = directory / "design.json"
    data = dict(experiment="учебный-пример", description="Учебное задание", evidence=evidence,
                assignments=[], work_plan=plan)
    if hypothesis is not None:
        data["hypothesis"] = hypothesis
    form.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    rev = design.register(db, form, "Учебный оператор", "Учебное согласование")
    order = work_order.issue(db, draft, rev, output)
    return db, draft, rev, order


class IssuedWorkbook(unittest.TestCase):
    def test_roundtrip(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "example.xlsx"
            db, draft, rev, order = example(root, out)
            second = root / "again.xlsx"
            self.assertEqual(order, work_order.issue(db, draft, rev, second))
            with closing(load_workbook(out)) as book, closing(load_workbook(second)) as copy:
                meta = dict(book["Задание"].values)
                self.assertEqual(meta["Дизайн"], rev)
                self.assertEqual(meta["Черновик"], draft)
                self.assertEqual(meta["Задание"], order)
                rows = list(book["Результаты"].values)[1:]
                self.assertEqual(rows, list(copy["Результаты"].values)[1:])
                self.assertEqual(len({r[0] for r in rows}), 5)
                self.assertEqual([r[2] for r in rows], [1, 2, 1, 2, 3])
                self.assertTrue(all(r[3:] == (None,None) for r in rows))
            with self.assertRaises(FileExistsError):
                work_order.issue(db, draft, rev, out)
            other = assignment.create(db, search.search(db, "X", "Y", "Z")["id"])
            with self.assertRaises(ValueError):
                work_order.issue(db, other, rev, root / "wrong.xlsx")


if __name__ == "__main__":
    unittest.main()
