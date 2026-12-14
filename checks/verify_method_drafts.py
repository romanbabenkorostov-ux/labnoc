"""Ввод, повтор, откат, вопросы и объединение методик."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from openpyxl import load_workbook

from labnoc import method_drafts as drafts, pilot_records, workspace_pair as pair


class Methods(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = pair.discover(self.root / "work")
        self.file = self.root / "Методики.xlsx"
        self.book = load_workbook(Path(__file__).resolve().parents[1] / "docs" / "methods.xlsx")
        self.addCleanup(self.book.close)
        self.sheet = self.book["Справочник"]
        self.blank = self.book["Бланк"]

    def read(self):
        self.book.save(self.file)
        return drafts.read_book(self.file)

    def test_import(self):
        with self.assertRaisesRegex(ValueError, "Учебные строки"):
            self.read()
        for col, value in enumerate(("Метод А", "Азот", "мг/кг", "План 1", "", "", "m:1"), 1):
            self.sheet.cell(7, col, value)
        self.blank["D4"] = "Метод Б"
        self.blank["D12"] = "Каков срок?"
        self.blank["A14"] = "Температура"
        with self.assertRaisesRegex(ValueError, "A14"):
            self.read()
        self.blank["B14"] = "Да"
        self.blank["D14"] = 0
        digest, cards = self.read()
        self.assertEqual(len(cards), 1)
        self.assertIn("источник — 0", cards[0][1][8])
        self.assertEqual(drafts.save(self.path, cards, self.file, digest), 1)
        self.assertEqual(drafts.save(self.path, cards, self.file, digest), 0)
        self.assertEqual(len(pilot_records.records(self.path, "ODSES · Вопросы авторам")[1]), 2)
        self.assertFalse(pilot_records.records(self.path, "ODSES · Методики")[1])
        self.sheet["C7"] = "г/кг"
        self.book.save(self.file)
        with self.assertRaisesRegex(ValueError, "изменилась"):
            drafts.save(self.path, cards, self.file, digest)
        hub = pair.discover(self.root / "hub")
        self.assertGreater(pair.merge(hub, self.path), 0)
        self.assertEqual(pair.merge(hub, self.path), 0)
        self.assertEqual(pilot_records.records(self.path, drafts.SECTION), pilot_records.records(hub, drafts.SECTION))
        self.assertEqual(len(pilot_records.records(hub, "ODSES · Вопросы авторам")[1]), 2)

    def test_reply_history(self):
        drafts.save(self.path, [("Ввод", ["Метод", "Азот", "мг/кг", "", "", "", "", "", "", ""])])
        def question(path):
            return pilot_records.records(path, pilot_records.QUESTIONS)[1][0]

        row = question(self.path)
        with self.assertRaises(ValueError):
            pilot_records.add_reply(self.path, row, [], " ", "Ответ")
        pilot_records.add_reply(self.path, row, [], "Письмо", "Уточним")
        with self.assertRaisesRegex(ValueError, "изменился"):
            pilot_records.add_reply(self.path, row, [], "Письмо", "Повтор")
        with closing(pair.connect(self.path, True)) as db:
            history = pilot_records.replies(db, row)
        pilot_records.add_reply(self.path, question(self.path), history, "Автор", "Приложение 1")
        hub = pair.discover(self.root / "hub")
        pair.merge(hub, self.path)
        self.assertEqual(pair.merge(hub, self.path), 0)
        self.assertEqual(question(hub)[4:7], ("open", None, 2))
        with closing(pair.connect(hub, True)) as db:
            self.assertEqual({r[2] for r in pilot_records.replies(db, row)}, {"Уточним", "Приложение 1"})

    def test_multiple_and_rollback(self):
        self.sheet["A7"], self.sheet["B7"], self.sheet["C7"] = "Метод", "Азот", "мг/кг"
        self.sheet["A8"] = "Другой"
        with self.assertRaisesRegex(ValueError, "A8"):
            self.read()
        self.sheet["B8"], self.sheet["C8"] = "Калий", "=1+2"
        with self.assertRaisesRegex(ValueError, "C8"):
            self.read()
        self.sheet["C8"] = "г/кг"
        self.blank["D7"] = "Участок 4"
        with self.assertRaisesRegex(ValueError, "одной методике"):
            self.read()
        self.blank["D7"] = None
        digest, cards = self.read()
        cards[1][1][6] = "demo:2"
        with self.assertRaisesRegex(ValueError, "учебная"):
            drafts.save(self.path, cards, self.file, digest)
        self.assertFalse(pilot_records.records(self.path, drafts.SECTION)[1])
        digest, cards = self.read()
        self.assertEqual(drafts.save(self.path, cards, self.file, digest), 2)
        with closing(pair.connect(self.path, True)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM method_question").fetchone()[0], 2)

    def test_blank_only(self):
        self.blank["D4"], self.blank["D5"] = "Метод", "Азот, мг/кг"
        digest, cards = self.read()
        self.assertEqual(cards[0][0], "Бланк!D4")
        with self.assertRaisesRegex(ValueError, "Единица"):
            drafts.save(self.path, cards, self.file, digest)
        cards[0][1][1:3] = ["Азот", "мг/кг"]
        self.assertEqual(drafts.save(self.path, cards, self.file, digest), 1)
