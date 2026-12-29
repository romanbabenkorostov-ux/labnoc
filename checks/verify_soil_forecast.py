"""Проверка прогноза по учебному ряду, включая поздний лабораторный результат."""
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QApplication, QWidget

from labnoc import soil_forecast as model, soil_sites as sites, workspace_pair as pair
from labnoc.soil_forecast_dialog import Forecast


def day(n):
    return date(2025, 1, n)


class ForecastTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = pair.discover(self.root / "source")
        self.site = sites.create_site(self.path, "Учебный", "Чернозём", "Пашня")
        sites.add_point(self.path, self.site, "Т", "Репер")
        self.fields = (sites.GROUPS[0], "Cu", "Почва", "мг/кг", "М")
        self.args = (self.path, self.site, "5", self.fields)
        prev = None
        for n, value in ((1, 10), (2, 9), (3, 8), (4, 90), (5, 7)):
            code = str(n)
            sites.add_sample(self.path, self.site, "Т", code, day(n).isoformat(),
                             "Отбор", "Автор", 0, 20, repeat=prev)
            sites.record(self.path, self.site, code, *self.fields, str(value), "Источник")
            if n != 4:
                model.confirm(self.path, self.site, code, self.fields, day(n))
            prev = code

    def test_available(self):
        first = model.series(*self.args)
        self.assertIsNone(first[3].available)
        with self.assertRaises(ValueError):
            model.confirm(self.path, self.site, "4", self.fields, day(2))
        model.confirm(self.path, self.site, "4", self.fields, day(6))
        with self.assertRaises(ValueError):
            model.confirm(self.path, self.site, "4", self.fields, day(4))
        target = pair.discover(self.root / "target")
        pair.merge(target, self.path)
        rows = model.series(target, *self.args[1:])
        self.assertEqual(rows[3].available, day(6))
        answer = model.calculate(rows, day(4), day(5))
        self.assertEqual(answer, model.calculate(first, day(4), day(5)))
        self.assertEqual(answer, (rows[:3], 6, rows[4], (1, 1)))
        self.assertEqual(model.calculate(rows[:3], day(4), day(5))[1:], (6, None, None))
        self.assertEqual(model.calculate(rows, day(3), day(4))[1:], (7, rows[3], (83, 82)))

    def test_limits(self):
        rows = model.series(*self.args)
        for start, end in [(2, 3), (3, 3), (3, 6)]:
            with self.assertRaises(ValueError):
                model.calculate(rows, day(start), day(end))
        rows[0] = rows[0]._replace(method="Новая")
        with self.assertRaisesRegex(ValueError, "Методика"):
            model.calculate(rows, day(3), day(5))
        rows[0] = rows[0]._replace(method="Отбор", value=100)
        with self.assertRaisesRegex(ValueError, "диапазона"):
            model.calculate(rows, day(3), day(5))

    def test_goal_and_sensitivity(self):
        rows = model.series(*self.args)
        known, *_ = model.calculate(rows, day(3), day(5))
        self.assertIn("05.01.2025", model.goal_date(known, day(3), day(5), 6))
        self.assertIn("не прогнозируется", model.goal_date(known, day(3), day(5), 5))
        self.assertEqual(model.sensitivity(known, day(3), day(5)), [])
        known, *_ = model.calculate(rows, day(5), day(6))
        limits = model.sensitivity(known, day(5), day(6))
        self.assertEqual(len(limits), 3)
        self.assertLess(min(limits), max(limits))
        with self.assertRaises(ValueError):
            model.goal_date(known, day(5), day(6), float("nan"))

    def test_window(self):
        app = QApplication.instance() or QApplication([])
        parent = QWidget()
        parent.path = self.path
        window = Forecast(parent, *self.args[1:])
        window.cutoff.setDate(QDate(2025, 1, 4))
        window.target.setDate(QDate(2025, 1, 5))
        self.assertIn("Прогноз 6 мг/кг", window.result.text())
        self.assertIn("Факт 7 мг/кг", window.result.text())
        self.assertEqual(window.table.topLevelItem(3).text(6), "Нет даты")
        window.close()
        parent.close()
