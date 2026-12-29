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

    def test_dialog(self):
        app = QApplication.instance() or QApplication([])
        window = QWidget()
        window.path = self.path
        window.guard = lambda fn: fn()
        dialog = Sites(window)
        self.assertEqual(dialog.table.topLevelItemCount(), 1)
        dialog.table.setCurrentItem(dialog.table.topLevelItem(0))
        self.assertTrue(dialog.repeat.isEnabled())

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
        dialog.close()
        window.close()
