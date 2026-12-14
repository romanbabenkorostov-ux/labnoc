import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import load_workbook
from labnoc import odses_exchange as exchange, odses_profiles as profiles, workspace_pair as pair


class Exchange(unittest.TestCase):
    def test_roundtrip(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = pair.discover(root)
            ref = profiles.custom_profile("Доза", "Почва", None)
            uid, rows = profiles.search(path, ref, "Фосфор")
            self.assertEqual(rows, [])
            with closing(pair.connect(path)) as db:
                row = profiles.history(db)[1][0]
            fields = exchange.draft(path, row)
            fields.update(project="Тест", author="А", executor="Б", goal="Поисковый",
                          method="Метод 1", unit="мг/кг", plots=3, parallels=3)
            output = exchange.issue(path, uid, fields, root)
            before = path.read_bytes()
            counts, issues = exchange.check(path, output)
            self.assertFalse(counts)
            self.assertEqual(len(issues), 10)
            self.assertIn("Среда-окружение!C2", issues[0])
            self.assertIn("Реакция-эффекты!D10", issues[-1])
            self.assertEqual(path.read_bytes(), before)
            with self.assertRaises(ValueError):
                exchange.receive(path, output)
            with closing(load_workbook(output)) as book:
                self.assertEqual(tuple(book.sheetnames), exchange.SHEETS)
                book[exchange.ENVIRONMENT]["C2"] = "Чернозём"
                sheet = book[exchange.REACTION]
                data = list(sheet.values)[1:]
                sheet.delete_rows(2, len(data))
                for i, original in enumerate(reversed(data)):
                    values = list(original)
                    values[3] = i
                    sheet.append(values)
                for n, value in enumerate(("<0,50", "<LOD", "<LOQ", "следы", None), 3):
                    sheet.cell(n, 4).value = value
                sheet["E7"] = "Нет пробы"
                book.save(output)
                counts, issues = exchange.check(path, output)
                self.assertEqual(issues, [])
                self.assertEqual(counts, {"Число": 4, "Верхняя граница": 1, "Ниже LOD": 1,
                                          "Ниже LOQ": 1, "Текст": 1, "Пропуск": 1})
                self.assertEqual(path.read_bytes(), before)
                digest = exchange.receive(path, output)
                self.assertEqual(exchange.receive(path, output), digest)
                with closing(pair.connect(path)) as db:
                    headers, rows = exchange.receipts(db)
                    self.assertEqual(len(rows), 9)
                    self.assertEqual(rows[0][2:5], (3, "1-3", 3))
                    self.assertEqual(rows[0][6], 0)
                    self.assertEqual(rows[1][10:14], ("Реакция-эффекты!D3", "Верхняя граница", "<", 0.5))
                    self.assertEqual(rows[2][11:14], ("Ниже LOD", "<", None))
                    self.assertEqual(rows[5][11:14], ("Пропуск", None, None))
                    self.assertEqual(rows[0][-4:], ("Метод 1", output.name, data[-1][0], digest))
                from labnoc.pilot_records import save_book
                export = root / "export.xlsx"
                save_book(export, headers, rows)
                with closing(load_workbook(export)) as saved:
                    self.assertEqual(list(saved.active.values), [headers, *rows])
                    self.assertEqual(saved.active["M2"].data_type, "s")
                sheet["D2"] = 42
                book.save(output)
                second = exchange.receive(path, output)
                self.assertNotEqual(second, digest)
                sheet["A2"] = sheet["A3"].value
                book.save(output)
                with self.assertRaises(ValueError):
                    exchange.receive(path, output)
                with closing(pair.connect(path, True)) as db:
                    versions = exchange.receipts(db)[1]
                    self.assertEqual(len(versions), 18)
                    self.assertEqual({r[-1]: r[6] for r in versions if r[-2] == data[-1][0]},
                                     {digest: 0, second: 42})
