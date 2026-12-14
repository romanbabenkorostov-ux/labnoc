"""Выводы по возвратам ODSES. Исправленная книга имеет другую квитанцию."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from openpyxl import load_workbook

from labnoc import odses_conclusion as research, odses_exchange as exchange, odses_profiles, workspace_pair as pair
from labnoc.portable_html import read_package


class Research(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = pair.discover(self.root / "work")
        ref = odses_profiles.custom_profile("Доза", "Почва", None)
        self.search, _ = odses_profiles.search(self.path, ref, "Азот")

    def book(self, hypothesis):
        fields = dict(project="Опыт", author="А", executor="Б", goal="Изучить эффект",
                      hypothesis=hypothesis, indicator="Азот", unit="мг/кг", method="Метод 1",
                      axes="Доза", variants="Контроль\nДоза 1", environment="Почва", plots=1, parallels=1)
        file = exchange.issue(self.path, self.search, fields, self.root)
        with closing(load_workbook(file)) as book:
            book[exchange.ENVIRONMENT]["C2"] = 0
            book[exchange.REACTION]["D2"] = 0
            book[exchange.REACTION]["E3"] = "Нет пробы"
            book.save(file)
        return file, exchange.receive(self.path, file)

    def test_keyboard(self):
        from checks.report_keyboard import verify
        verify(self)

    def test_versions(self):
        file, digest = self.book("Гипотеза <1>")
        target = self.root / "Отчёт.html"
        with self.assertRaises(ValueError):
            research.save(target, research.report(self.path, digest))
        for outcome, reason, author in (("подтверждена", " ", "А"), ("не подтверждена", "Текст", ""),
                                        ("поисковый опыт", "Текст", "А")):
            with self.assertRaises(ValueError):
                research.register(self.path, digest, 0, outcome, reason, author)
        research.register(self.path, digest, 0, "недостаточно данных", "Первая запись", "Автор")
        with self.assertRaisesRegex(ValueError, "изменён"):
            research.register(self.path, digest, 0, "подтверждена", "Старая версия", "А")
        research.register(self.path, digest, 1, "не подтверждена", "Вторая <script>", "Б")
        self.assertEqual(exchange.receive(self.path, file), digest)
        hub = pair.discover(self.root / "hub")
        pair.merge(hub, self.path)
        self.assertEqual(pair.merge(hub, self.path), 0)
        snapshot = research.report(hub, digest)
        self.assertEqual(snapshot[1], 2)
        research.save(target, snapshot)
        data = target.read_bytes()
        with self.assertRaises(ValueError):
            research.save(target, snapshot)
        self.assertEqual(data, target.read_bytes())
        page = data.decode()
        self.assertLess(page.index("Вторая &lt;script&gt;"), page.index("Первая запись"))
        self.assertIn("Гипотеза &lt;1&gt;", page)
        self.assertIn("Нет пробы", page)
        self.assertIn("<td>0</td>", page)
        self.assertIn("Реакция-эффекты!D3", page)
        self.assertEqual(read_package(data)["sources"][0]["sha256"], digest)
        with closing(pair.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM odses_result_review").fetchone()[0], 0)
            for sql in ("DELETE FROM odses_conclusion", "UPDATE odses_conclusion SET version=3"):
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(sql)
        with closing(load_workbook(file)) as book:
            book[exchange.REACTION]["D2"] = 3
            book.save(file)
        new = exchange.receive(self.path, file)
        self.assertNotEqual(new, digest)
        self.assertEqual(research.report(self.path, new)[1], 0)

    def test_exploratory(self):
        _, digest = self.book("")
        self.assertEqual(research.report(self.path, digest)[2], ("поисковый опыт",))
        with self.assertRaises(ValueError):
            research.register(self.path, digest, 0, "подтверждена", "Текст", "Автор")
        research.register(self.path, digest, 0, "поисковый опыт", "Текст", "Автор")
        self.assertEqual(research.report(self.path, digest)[1], 1)
