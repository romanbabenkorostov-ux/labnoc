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
            self.assertEqual(exchange.check(path, output), 9)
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
                book.save(output)
                digest = exchange.receive(path, output)
                self.assertEqual(exchange.receive(path, output), digest)
                with closing(pair.connect(path)) as db:
                    rows = exchange.receipts(db)[1]
                    self.assertEqual(len(rows), 9)
                    self.assertEqual(rows[0][2:5], (3, "1-3", 3))
                    self.assertEqual(rows[0][6], 0)
                sheet["A2"] = sheet["A3"].value
                book.save(output)
                with self.assertRaises(ValueError):
                    exchange.receive(path, output)
