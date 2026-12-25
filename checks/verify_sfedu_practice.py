"""Интерактивный маршрут Ф2 на изолированной паре."""
import os
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from openpyxl import load_workbook
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QPushButton

from labnoc import sfedu_analysis as model, sfedu_archive, user_guide, workspace_pair as pair
from labnoc.desktop import Desktop
from labnoc.sfedu_practice import Practice, SHEET


@unittest.skipUnless(os.getenv("SFEDU_DEC25"), "Нужна редакция ЮФУ 25.12")
class Training(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.desktop = Desktop()
        self.addCleanup(self.desktop.close)
        self.desktop.settings = QSettings(str(self.root / "test.ini"), QSettings.IniFormat)
        self.path = pair.discover(self.root / "work")
        self.desktop.open_database(self.path)
        self.source = Path(os.environ["SFEDU_DEC25"])
        location = patch("labnoc.desktop.app_folder", return_value=self.root)
        location.start()
        self.addCleanup(location.stop)
        folder = self.root / "SFEDU"
        folder.mkdir()
        (folder / "SFEDU-2026-12-25-reports.sqlite").write_bytes(self.source.read_bytes())

    def open(self):
        self.t = Practice(self.desktop)
        self.t.show()
        self.app.processEvents()
        self.assertEqual(len(self.t.records), 54)
        return self.t

    def choose(self, box, index):
        box.setCurrentIndex(index)
        box.activated.emit(index)
        self.app.processEvents()

    def compare(self):
        t = self.t
        self.choose(t.series, 1)
        self.assertEqual(t.step, 0)
        self.assertTrue(t.message.text())
        self.choose(t.series, t.series.findText(SHEET))
        self.choose(t.metrics, 2)
        t.build.click()
        self.assertEqual(t.table.topLevelItemCount(), 54)
        t.compare.click()
        self.assertEqual(t.table.topLevelItemCount(), 5)
        t.view.setCurrentIndex(2)
        self.choose(t.base, 2)
        self.assertEqual(t.step, 5)
        t.back.click()
        self.assertEqual(t.view.currentIndex(), 2)
        self.assertEqual(t.base.currentIndex(), 0)
        self.choose(t.base, 2)
        t.delta.setText("22,6")
        QTest.keyClick(t.delta, Qt.Key_Return)
        self.assertEqual(t.step, 5)
        t.delta.setText("0,31")
        QTest.keyClick(t.delta, Qt.Key_Return)
        self.assertEqual(t.step, 6)

    def answer(self):
        t = self.t
        self.choose(t.answer, 1)
        self.assertEqual(t.step, 6)
        self.choose(t.answer, 2)
        self.choose(t.decision, 2)
        t.author.setText("Автор")
        QTest.keyClick(t.author, Qt.Key_Return)
        self.assertEqual(t.step, 9)

    def test_follow_printed_steps(self):
        from PySide6.QtWidgets import QComboBox, QLineEdit, QTextBrowser

        guide = []

        def read(dialog):
            guide.append(dialog.findChild(QTextBrowser).toPlainText())
            dialog.close()

        with patch("PySide6.QtWidgets.QDialog.exec", read):
            user_guide.show(self.desktop)
        t = self.open()
        for i, control in enumerate(t.targets):
            self.assertEqual(t.step, i)
            action = t.task.text()
            self.assertIn(action, guide[0])
            if isinstance(control, QComboBox):
                self.assertIn("«" + control.itemText(0) + "»", action)
                selected = action.split("«")[-1].split("»")[0]
                index = control.findText(selected, Qt.MatchExactly)
                self.assertGreater(index, 0)
                self.choose(control, index)
            elif isinstance(control, QLineEdit):
                self.assertIn(control.placeholderText(), action)
                value = action.split("введите ")[1].split(" без кавычек")[0].split(" и нажмите")[0].strip("«»")
                self.assertEqual(value, "0,31" if control == t.delta else "Учебный пример")
                control.setText(value)
                QTest.keyClick(control, Qt.Key_Return)
            else:
                self.assertIn("«" + control.text() + "»", action)
                if control == t.export:
                    self.assertIn("«" + t.finish.text() + "»", action)
                    t.finish.click()
                else:
                    control.click()

    def test_four_training_buttons(self):
        from labnoc.sfedu_practice import ROUTES
        from PySide6.QtWidgets import QGroupBox, QTextBrowser

        for topic, title in ROUTES.items():
            def click(dialog):
                dialog.show()
                self.app.processEvents()
                group = dialog.findChild(QGroupBox)
                self.assertEqual(group.title(), "Выберите маршрут обучения")
                self.assertTrue(group.font().bold())
                self.assertGreater(group.font().pointSizeF(), dialog.font().pointSizeF())
                self.assertIn(group.title(), dialog.findChild(QTextBrowser).toPlainText())
                buttons = {b.text(): b for b in group.findChildren(QPushButton) if b.isVisible()}
                self.assertTrue(set(ROUTES.values()) <= buttons.keys())
                buttons[title].click()

            with patch("PySide6.QtWidgets.QDialog.exec", click), patch("labnoc.sfedu_practice.launch") as launch:
                user_guide.show(self.desktop)
                launch.assert_called_once_with(self.desktop, topic)

    def test_isolation_and_resume(self):
        def start(dialog):
            next(b for b in dialog.findChildren(QPushButton) if b.text() == "Найти опыт").click()
        with patch("PySide6.QtWidgets.QDialog.exec", start):
            user_guide.show(self.desktop)
        t = self.t = self.desktop.findChild(Practice)
        self.app.processEvents()
        self.assertFalse(t.isModal())
        self.assertTrue(t.isVisible())
        self.assertFalse(t.shade.mask().contains(t.series.geometry().center()))
        self.assertTrue(t.shade.mask().contains(t.author.geometry().center()))
        t.mode.setCurrentIndex(1)
        self.assertTrue(t.shade.isHidden())
        self.assertTrue(t.author.isEnabled())
        t.mode.setCurrentIndex(2)
        self.assertTrue(t.coach.isHidden())
        t.mode.setCurrentIndex(0)
        t.hint.click()
        self.assertTrue(t.help.text())
        t.skip.click()
        self.assertEqual(t.step, 1)
        t.back.click()
        self.compare()
        t.leave.click()
        self.app.processEvents()
        t = self.open()
        self.assertEqual(t.step, 6)
        self.assertEqual(t.delta.text(), "0,31")
        self.answer()
        t.save.click()
        self.assertEqual(t.saved["relation"], "Поддерживает")
        path = self.root / "result.xlsx"
        from labnoc.sfedu_workbook_guide import SHEETS
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")), \
                patch.object(QMessageBox, "exec", return_value=QMessageBox.Yes) as ask, \
                patch("labnoc.sfedu_practice.QDesktopServices.openUrl", return_value=True) as launch:
            t.export.click()
            ask.assert_called_once()
            launch.assert_called_once()
            self.assertTrue(path.samefile(launch.call_args.args[0].toLocalFile()))
            t.export.click()  # Уже существующая книга остаётся без изменений.
            ask.assert_called_once()
            launch.assert_called_once()
        with closing(load_workbook(path)) as book:
            self.assertEqual(book.sheetnames, list(SHEETS))
            self.assertEqual(book.active.title, "Итоги")
            self.assertEqual(book["Выборка"].max_row, 60)
            self.assertEqual(book["Вывод Ф2"]["B7"].value, "Учебная копия")
            for i, sheet in enumerate(book):
                self.assertEqual(tuple(sheet.cell(j, 2).value for j in (2, 3, 4)), SHEETS[sheet.title])
                self.assertEqual(sheet.freeze_panes, "A7")
                self.assertEqual(sheet["B5"].hyperlink.location,
                                 f"'{book.sheetnames[(i+1) % len(SHEETS)]}'!A1")
                if sheet.max_row > 6:
                    self.assertTrue(sheet.auto_filter.ref.startswith("A6:"))
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.root / "other"), "")), \
                patch.object(QMessageBox, "exec", return_value=QMessageBox.No) as ask, \
                patch("labnoc.sfedu_practice.QDesktopServices.openUrl") as launch:
            t.export.click()
            ask.assert_called_once()
            launch.assert_not_called()
            self.assertTrue((self.root / "other.xlsx").is_file())
        t.back.click()
        self.assertIsNone(t.saved)
        self.assertTrue(path.exists())
        with closing(pair.connect(self.path, True)) as db:
            for table in ("sfedu_archive", "sfedu_analysis", "sfedu_groups", "sfedu_review"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
        key = t.key
        t.finish.click()
        self.assertFalse(self.desktop.settings.contains(key))

    def test_work_confirmation_and_rollback(self):
        t = self.open()
        t.environment.setCurrentIndex(1)
        self.assertFalse(t.work)
        data = sfedu_archive.receive(self.path, self.source)
        t.environment.setCurrentIndex(1)
        self.assertTrue(t.work)
        self.compare()
        self.answer()
        with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            t.save.click()
        self.assertIsNone(t.saved)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            with patch.object(sfedu_archive, "record_review", side_effect=ValueError("test")):
                with self.assertRaises(ValueError):
                    t.record()
            with closing(pair.connect(self.path, True)) as db:
                self.assertFalse(model.graph(db, data.digest)[0])
            t.save.click()
        uid = t.saved
        self.assertEqual(t.step, 10)
        t.back.click()
        with closing(pair.connect(self.path, True)) as db:
            nodes, links = model.graph(db, data.digest)
            self.assertEqual(len(nodes), 2)
            self.assertEqual(len(model.snapshot(nodes[uid])), 54)
            self.assertEqual(next(iter(links.values()))[0], "Поддерживает")
        t.close()
