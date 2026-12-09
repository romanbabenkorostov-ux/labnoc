"""Проверка истории назначений во временном архиве."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from labnoc.design import REGISTRY, read, register


class DesignHistory(unittest.TestCase):
    def test_assignment_history(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            form, db = root / "form.json", root / "archive.sqlite"
            (root / "basis.txt").write_text("Учебный протокол", encoding="utf-8")
            evidence = {"file": "basis.txt", "locator": "пункт 1"}
            data = {"experiment": "test", "description": "Учебный опыт",
                    "evidence": evidence, "assignments": []}

            def save():
                form.write_text(json.dumps(data), encoding="utf-8")

            def add(parent=None):
                return register(db, form, "тест", "проверка", parent)

            save()
            with ThreadPoolExecutor(max_workers=2) as pool:
                first, retry = pool.map(add, [None, None])
            self.assertEqual(first, retry)
            person = json.loads(REGISTRY.read_bytes())["people"][0]
            assignment = {"person": person["id"], "role": "исполнитель",
                          "scope": "учебный замер", "evidence": evidence}
            data["assignments"].append(assignment)
            save()
            with self.assertRaises(ValueError):
                add()
            second = add(first)
            self.assertEqual(second, add(first))
            current = read(db, second)
            self.assertEqual((current["ordinal"], current["previous"]), (2, first))
            self.assertEqual(current["assignments"][0]["full_name"], person["full_name"])
            self.assertEqual(read(db, first)["assignments"], [])
            assignment["person"] = "неизвестный"
            save()
            with self.assertRaises(ValueError):
                add(second)
            assignment["person"] = person["id"]
            assignment["evidence"] = {"file": "missing", "locator": "пункт 2"}
            save()
            with self.assertRaises(FileNotFoundError):
                add(second)
            data["assignments"] = []
            save()
            with self.assertRaises(ValueError):
                add(first)
            self.assertEqual(read(db, add(second))["ordinal"], 3)


if __name__ == "__main__":
    unittest.main()
