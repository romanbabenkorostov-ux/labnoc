"""Выводы по возвратам ODSES. Исправленная книга имеет другую квитанцию."""
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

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

    def book(self, hypothesis, values=(0, None)):
        fields = dict(project="Опыт", author="А", executor="Б", goal="Изучить эффект",
                      hypothesis=hypothesis, indicator="Азот", unit="мг/кг", method="Метод 1",
                      axes="Доза", variants="Контроль\nДоза 1", environment="Почва", plots=1, parallels=1)
        file = exchange.issue(self.path, self.search, fields, self.root)
        with closing(load_workbook(file)) as book:
            book[exchange.ENVIRONMENT]["C2"] = 0
            for n, value in enumerate(values, 2):
                book[exchange.REACTION][f"D{n}"] = value
                if value is None:
                    book[exchange.REACTION][f"E{n}"] = "Нет пробы"
            book.save(file)
        return file, exchange.receive(self.path, file)

    def test_keyboard(self):
        from checks.report_keyboard import verify
        verify(self)

    def test_comparison_window(self):
        from checks.report_keyboard import compare_in_window
        compare_in_window(self)

    def test_missing_window(self):
        from checks.report_keyboard import compare_in_window
        compare_in_window(self, missing=True)

    def test_comparison_versions(self):
        file, digest = self.book("", (303, 336))
        first = research.report(self.path, digest)
        base, other = first.options
        with self.assertRaises(ValueError):
            research.register(self.path, digest, 0, "поисковый опыт", "Описание", "А", baseline="чужой")
        for n, key in enumerate((base, other)):
            research.register(self.path, digest, n, "поисковый опыт", "Описание", "А", baseline=key)
        file.unlink()
        hub = pair.discover(self.root / "shared")
        pair.merge(hub, self.path)
        self.assertEqual(pair.merge(hub, self.path), 0)
        saved = research.report(hub, digest)
        self.assertEqual(saved.baseline, other)
        self.assertLess(saved.page.index("ниже на 33"), saved.page.index("выше на 33"))
        self.assertIn("10,9", saved.page)
        self.assertIn("9,8", saved.page)
        self.assertIn("Реакция-эффекты!D3", saved.page)
        with closing(pair.connect(hub)) as db:
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("DELETE FROM odses_comparison")

    def test_boundaries(self):
        for values, expected in (((0, 3), "процент не определён"), ((2, 2), "совпадают"),
                                 ((10, 8), "20,0"), ((10.001, 10.002), "менее 0,1"),
                                 ((-2, -1), "отрицательной")):
            _, digest = self.book("", values)
            rows = research.report(self.path, digest).options
            self.assertIn(expected, research.compare(rows, next(iter(rows)))[1])
        for values in ((0, None), ("<LOD", 3)):
            _, digest = self.book("", values)
            self.assertFalse(research.report(self.path, digest).options)

    def test_upgrade_and_rollback(self):
        def old_return(db, uid, name, data, facts, rows):
            db.execute("INSERT INTO odses_receipt VALUES (?,?,?,?,?,?,?)",
                       (pair.digest(data), uid, "2026-12-14", name, data, pair.dumps(facts), pair.dumps(rows)))
            return pair.digest(data)

        with patch.object(pair, "HEAD", "0020_odses_conclusion"), patch.object(exchange, "store_return", old_return):
            self.path = pair.discover(self.root / "previous")
            ref = odses_profiles.custom_profile("Доза", "Почва", None)
            self.search, _ = odses_profiles.search(self.path, ref, "Азот")
            _, digest = self.book("", (1, 2))
            research.register(self.path, digest, 0, "поисковый опыт", "Архив", "Автор")
        pair.adopt(self.path)
        old = research.report(self.path, digest)
        self.assertIn("Архив", old.page)
        self.assertEqual(old.baseline, "")
        with closing(pair.connect(self.path)) as db:
            db.execute("""CREATE TRIGGER interrupt_save BEFORE INSERT ON odses_comparison
                          BEGIN SELECT RAISE(ABORT,'interrupted'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "interrupted"):
            research.register(self.path, digest, 1, "поисковый опыт", "Новый", "А",
                              baseline=next(iter(old.options)))
        self.assertEqual(research.report(self.path, digest).version, 1)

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
