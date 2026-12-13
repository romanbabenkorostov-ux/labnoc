"""Проверки структуры обменной книги и повторностей на нескольких листах."""
import unittest
from openpyxl import Workbook
from labnoc import measurement_book as mb


class MeasurementBook(unittest.TestCase):
    def setUp(self):
        self.book = Workbook()
        self.sheet = mb.create(self.book, "Опыт", ["A"], ["Почва"])
        self.row = ["A/K", "A", "Почва", "K", "повторность", 1, None, None, 0, "мг/кг"]
        self.sheet.append(self.row)
        self.extra = self.book.create_sheet(mb.REACTION + "-2")
        self.extra.append(mb.HEADERS)

    def tearDown(self):
        self.book.close()

    def test_multiple_sheets(self):
        row = self.row.copy()
        row[5] = 2
        self.extra.append(row)
        row[4:8] = ["агрегат", None, "среднее", 2]
        self.extra.append(row)
        self.assertEqual(mb.validate(self.book), 3)

    def test_duplicate_across_sheets(self):
        self.extra.append(self.row)
        with self.assertRaisesRegex(ValueError, "повтор записи"):
            mb.validate(self.book)

    def test_explicit_kind(self):
        self.sheet["E2"] = None
        with self.assertRaisesRegex(ValueError, "явный вид"):
            mb.validate(self.book)

    def test_aggregate_requires_method(self):
        self.sheet["E2"] = "агрегат"
        self.sheet["F2"] = None
        with self.assertRaisesRegex(ValueError, "способ агрегации"):
            mb.validate(self.book)
        self.sheet["G2"] = "медиана"
        self.assertEqual(mb.validate(self.book), 1)

    def test_required_worksheets(self):
        for name in (mb.SOIL, mb.PASSPORT):
            del self.book[name]
        with self.assertRaisesRegex(ValueError, "Паспорт и роли.*Среда-почва"):
            mb.validate(self.book)
