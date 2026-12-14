"""Проверка выбора исторической версии для HTML-карточек."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from openpyxl import Workbook

from labnoc.archive2025 import export
from labnoc.design import REGISTRY, register


class CardDesign(unittest.TestCase):
    def test_selected_revision(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            book_path = root / "archive.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Лист1"
            sheet["A1"], sheet["O1"] = "Большой опыт", "Маленький опыт"
            for start, primary, total in ((1, 20, 29), (8, 20, 29), (15, 14, 27)):
                for header, last, width in ((2, primary, 5 if start == 15 else 6), (23, total, 3)):
                    sheet.cell(header, start, "Вариант")
                    for col in range(start + 1, start + width + 1):
                        sheet.cell(header, col, f"Показатель {col}")
                    for row in range(header + 1, last + 1):
                        sheet.cell(row, start, f"Вариант {row}")
                        for col in range(start + 1, start + width + 1):
                            sheet.cell(row, col, row + col)
            workbook.save(book_path)
            db = root / "design.sqlite"
            form = root / "design.json"
            basis = {"file": book_path.name, "locator": "Лист1!A1:N20"}
            data = {"experiment": "labnoc-2025-large", "description": "Исходный дизайн",
                    "evidence": basis, "assignments": []}
            form.write_text(json.dumps(data), encoding="utf-8")
            first = register(db, form, "проверка", "учебная версия")
            person = json.loads(REGISTRY.read_bytes())["people"][0]
            data["assignments"].append({"role": "исполнитель", "person": person["id"],
                                        "scope": "показатель <A>", "evidence": basis})
            form.write_text(json.dumps(data), encoding="utf-8")
            second = register(db, form, "проверка", "учебное назначение", first)
            out = root / "cards"
            large, small = out / "2025-large.html", out / "2025-small.html"
            export(book_path, out, database=db, large_design=second)
            text = large.read_text(encoding="utf-8")
            self.assertIn(second, text)
            self.assertIn(person["full_name"], text)
            self.assertIn("показатель &lt;A&gt;", text)
            self.assertIn("Лист1!A1:N20", text)
            self.assertNotIn(", исполнитель,", text)
            self.assertNotIn(second, small.read_text(encoding="utf-8"))
            with self.assertRaises(ValueError):
                export(book_path, out, database=db, small_design=first)
            self.assertEqual(text, large.read_text(encoding="utf-8"))
            export(book_path, out, database=db, large_design=first)
            text = large.read_text(encoding="utf-8")
            self.assertIn(first, text)
            self.assertNotIn(person["full_name"], text)
            self.assertIn(", исполнитель,", text)
            sheet["A3"] = "изменение"
            workbook.save(book_path)
            workbook.close()
            with self.assertRaises(ValueError):
                export(book_path, out, database=db, large_design=first)
            export(book_path, out)
            self.assertNotIn(first, large.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
