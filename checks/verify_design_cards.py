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
            for col in ("A", "H", "O"):
                for row in (2, 23):
                    sheet[f"{col}{row}"] = "Вариант"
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
