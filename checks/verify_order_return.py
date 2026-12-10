from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from openpyxl import load_workbook

from checks.verify_work_order import example
from labnoc.order_return import read_receipt, receive


class WorkbookReturn(unittest.TestCase):
    def test_receive_and_correct(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "filled.xlsx"
            db, _, design, _ = example(root, out)
            with self.assertRaisesRegex(ValueError, "Результаты!D2"):
                receive(db, out)
            with closing(load_workbook(out)) as book:
                sheet = book["Результаты"]
                for n, value in enumerate((0, -1.5, "ниже предела", None, 4), 2):
                    sheet[f"D{n}"] = value
                sheet["E5"] = "Проба отсутствует"
                book.save(out)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    ids = list(pool.map(lambda _: receive(db, out), range(2)))
                first = read_receipt(db, ids[0])
                self.assertEqual(ids[0], ids[1])
                self.assertEqual(first["design"], design)
                self.assertEqual([r["value"] for r in first["results"]], [0, -1.5, "ниже предела", None, 4])
                self.assertEqual(first["results"][3]["cell"], "Результаты!D5")
                bad = root / "bad.xlsx"
                for tab, cell, replacement in (("Задание", "B12", "другая среда"),
                                              ("Результаты", "A6", sheet["A2"].value),
                                              ("Результаты", "D6", "=1+2")):
                    target = book[tab][cell]
                    before = target.value
                    target.value = replacement
                    book.save(bad)
                    with self.assertRaisesRegex(ValueError, f"{tab}!{cell}"):
                        receive(db, bad, ids[0])
                    target.value = before
                sheet["D6"] = 5
                book.save(bad)
                with self.assertRaisesRegex(ValueError, "previous"):
                    receive(db, bad)
                second = read_receipt(db, receive(db, bad, ids[0]))
                self.assertEqual(second["ordinal"], 2)
                self.assertEqual(second["previous"], ids[0])
                self.assertEqual(second["results"][-1]["value"], 5)
                self.assertEqual(read_receipt(db, ids[0]), first)


if __name__ == "__main__":
    unittest.main()
