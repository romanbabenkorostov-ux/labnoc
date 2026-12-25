"""Сверка расчётов, снимков, графа и выгрузки без изменения рабочей базы."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from openpyxl import load_workbook

from labnoc import sfedu_groups as groups, sfedu_analysis as model, workspace_pair as pair


class GroupChecks(unittest.TestCase):
    def test_compare(self):
        self.assertIsNone(groups.compare([1], [0], True)[3])
        self.assertIsNone(groups.compare([7], [6], False)[3])
        self.assertEqual(groups.compare([1, 6, 8], [2, 2, 2], True)[-1], "Смена знака")
        self.assertEqual(groups.compare([1, 2, 3], [4, 5, 6], True)[-2], "Ниже")
        self.assertEqual(groups.compare([1, 2, 3], [3, 5, 6], True)[-2], "Перекрытие")

    def test_partial(self):
        sheet = next(iter(groups.LAYOUT))
        record = ("Нафталин", 12, "нг/г", 2025, "Ф", "почва", "n1", "", "", sheet, "L5")
        pages = groups.calculate({(9, sheet, "L5"): record})
        self.assertIsNone(dict((name, rows) for name, _, rows in pages)["Группы"][0][9])
        with self.assertRaises(ValueError):
            groups.calculate({(1, sheet, "L5"): record})

    @unittest.skipUnless(os.getenv("SFEDU_DEC25"), "Нужен проверенный архив ЮФУ")
    def test_window_and_snapshot(self):
        from PySide6.QtCore import QSettings
        from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QLineEdit
        from labnoc.desktop import Desktop
        from labnoc.sfedu_dialog import ArchiveDialog
        from labnoc.sfedu_analysis_dialog import AnalysisDialog
        from labnoc.sfedu_groups_dialog import GroupsDialog

        app = QApplication.instance() or QApplication([])
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        window = Desktop()
        self.addCleanup(window.close)
        window.settings = QSettings(str(root / "test.ini"), QSettings.IniFormat)
        path = pair.discover(root / "work")
        window.open_database(path)
        archive = ArchiveDialog(window)
        self.addCleanup(archive.close)
        archive.load(Path(os.environ["SFEDU_DEC25"]))
        parent = AnalysisDialog(archive)
        self.assertTrue(parent.groups.isEnabled())
        view = GroupsDialog(parent)
        view.show()
        app.processEvents()
        tables = {name: rows for name, headers, rows in view.pages}
        for name, headers, rows in view.pages:
            self.assertTrue(all(len(r) == len(headers) for r in rows), name)
        for name, count in (("Все варианты", 711), ("Микрополе", 171), ("НК и сочетание", 540),
                            ("Группы", 3599), ("Смена знака", 9), ("Год и зона", 95), ("Проверка", 2)):
            self.assertEqual(len(tables[name]), count, name)
        soil = tables["Загрязнители"]
        self.assertEqual((len(soil), sum(r[7] < r[5] for r in soil)), (100, 99))
        self.assertEqual(sum(r[9] == "Ниже" for r in soil), 97)
        self.assertEqual(sum(r[6] is not None and r[7] < r[6] for r in soil), 68)
        yields = [r for r in tables["Микрополе"] if r[3] == "Урожайность"]
        self.assertEqual(sorted(round(r[7], 2) for r in yields), [0.31, 0.75])
        view.page.setCurrentIndex(1)
        view.search.setText("Урожайность")
        self.assertTrue(view.chart.isVisible())
        self.assertEqual(view.table.currentItem().text(3), "Урожайность")

        def fill(box):
            box.findChildren(QLineEdit)[1].setText("Исследователь")
            return QDialog.Accepted

        with patch.object(QDialog, "exec", fill):
            view.save()
        uid = parent.saved.currentData()
        self.assertEqual(uid, view.node.uid)
        view.close()
        with patch.object(groups, "calculate", side_effect=AssertionError):
            restored = GroupsDialog(parent)
        self.assertEqual(pair.dumps(view.pages), pair.dumps(restored.pages))
        self.assertFalse(restored.save_button.isEnabled())
        with closing(pair.connect(path)) as db, self.assertRaises(sqlite3.IntegrityError):
            db.execute("DELETE FROM sfedu_groups")
        hypothesis = model.save(path, archive.data, "H1", "Автор", "Проверка")
        model.connect(path, archive.data.digest, hypothesis, uid, model.EVIDENCE[0], [], "Автор", "Сравнение")
        destination = pair.discover(root / "destination")
        pair.merge(destination, path)
        self.assertEqual(model.group_report(destination, uid), model.group_report(path, uid))
        file = root / "report.xlsx"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(file), "")):
            restored.export()
        book = load_workbook(file, read_only=True)
        self.assertEqual(book["Группы"].max_row, 3600)
        self.assertEqual(book["Паспорт"]["B5"].value, uid)
        book.close()
        restored.close()
        parent.close()
