"""Регистрация, повторный отбор и обмен между рабочими парами."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtCore import QDate

from labnoc import soil_sites as sites, workspace_pair as pair
from labnoc.soil_site_dialog import Sites


class SoilSites(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = pair.discover(self.root / "source")
        self.site = sites.create_site(self.path, "Север", "Чернозём", "Пашня")
        sites.add_point(self.path, self.site, "Т1", "У репера")
        sites.add_sample(self.path, self.site, "Т1", "А", "2024-05-01", "М1", "Иванов", 0, 20)

    def test_repeat_and_merge(self):
        sites.add_point(self.path, self.site, "Т2", "У дороги")
        for point, bottom, day, code in (("Т2", 20, "02", "Б"), ("Т1", 10, "02", "Б"),
                                         ("Т1", 20, "01", "Б"), ("Т1", 20, "02", "А")):
            with self.assertRaises(ValueError):
                sites.add_sample(self.path, self.site, point, code, "2024-05-" + day,
                                 "М1", "Иванов", 0, bottom, repeat="А")
        sites.add_sample(self.path, self.site, "Т1", "Б", "2024-05-02", "М2", "Петров", 0, 20, repeat="А")
        target = pair.discover(self.root / "target")
        pair.merge(target, self.path)
        self.assertEqual(pair.merge(target, self.path), 0)
        rows = sites.history(pair.adopt(target), self.site, "Т1")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1], ("2024-05-02", "Б", 0, 20, "М2", "Петров", "А"))

    def test_diagnosis(self):
        sites.add_sample(self.path, self.site, "Т1", "Б", "2024-06-02", "М1", "Иванов", 0, 20, repeat="А")
        sites.add_sample(self.path, self.site, "Т1", "В", "2024-06-03", "М2", "Иванов", 0, 20, repeat="Б")

        def add(code, value, unit="мг/кг", assay="М3"):
            sites.record(self.path, self.site, code, sites.GROUPS[0], "Cu", "Почва", unit, assay, value, "П-" + code)

        for value in ("", "NaN", "inf", "< 1", "1e-500"):
            with self.assertRaises(ValueError):
                add("А", value)
        add("А", "1,5")
        add("Б", "0")
        add("Б", "3", "мкг/кг")
        add("Б", "5", assay="М4")
        add("В", "2")
        with self.assertRaises(ValueError):
            add("Б", "12")
        target = pair.discover(self.root / "target")
        pair.merge(target, self.path)
        previous, changed, rows = sites.diagnosis(target, self.site, "Б")
        self.assertEqual((previous, changed), ("А", False))
        self.assertEqual(rows[0][5:], (1.5, 0, -1.5, "П-А", "П-Б"))
        self.assertEqual(len(rows), 5)
        self.assertTrue(all(r[7] is None for r in rows[1:]))
        self.assertTrue(all(r[6] is None for r in rows[-2:]))
        _, changed, rows = sites.diagnosis(target, self.site, "В")
        self.assertTrue(changed)
        self.assertTrue(all(r[7] is None for r in rows))

    def test_dialog(self):
        app = QApplication.instance() or QApplication([])
        window = QWidget()
        window.path = self.path
        window.guard = lambda fn: fn()
        dialog = Sites(window)
        self.assertEqual(dialog.table.topLevelItemCount(), 1)
        dialog.table.setCurrentItem(dialog.table.topLevelItem(0))
        self.assertTrue(dialog.repeat.isEnabled())
        self.assertEqual(dialog.results.topLevelItemCount(), 3)
        self.assertEqual(dialog.results.topLevelItem(0).text(6), "Нет данных")

        def measure(title, fields, save):
            fields[0][1].setCurrentIndex(2)
            for (_, field), value in zip(fields[1:], ("Урожайность", "Зерно", "т/га", "Взвешивание", "0", "А1")):
                field.setText(value)
            save()

        dialog.form = measure
        dialog.reading()
        self.assertEqual(dialog.results.topLevelItem(2).text(6), "0,0")

        def fill(title, fields, save):
            code, day, top, bottom, method, collector = (f for _, f in fields)
            self.assertTrue(top.isReadOnly() and bottom.isReadOnly())
            self.assertEqual((top.value(), bottom.value(), method.text()), (0, 20, "М1"))
            code.setText("В")
            collector.setText("Петров")
            day.setDate(QDate(2025, 5, 1))
            save()

        dialog.form = fill
        dialog.sample(True)
        self.assertEqual(dialog.table.topLevelItem(1).text(6), "А")
        dialog.table.setCurrentItem(dialog.table.topLevelItem(1))
        dialog.results.setCurrentItem(dialog.results.topLevelItem(2))

        def copy_definition(title, fields, save):
            self.assertEqual(fields[0][1].currentIndex(), 2)
            self.assertEqual([f.text() for _, f in fields[1:]],
                             ["Урожайность", "Зерно", "т/га", "Взвешивание", "", ""])
            fields[5][1].setText("1,2")
            fields[6][1].setText("Б1")
            save()

        dialog.form = copy_definition
        dialog.reading()
        self.assertEqual(dialog.results.topLevelItem(2).text(7), "1,2")
        dialog.close()
        window.close()
