from tempfile import TemporaryDirectory
from pathlib import Path
import unittest
from unittest.mock import patch

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QWidget, QFileDialog
from labnoc import sfedu_lessons as lessons
from labnoc.sfedu_practice import Practice, launch


class Routes(unittest.TestCase):
    def test_roundtrip(self):
        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as folder:
            root = Path(folder)
            desktop = QWidget()
            desktop.guard = lambda f: f()
            desktop.settings = QSettings(str(root / "test.ini"), QSettings.IniFormat)
            desktop.path = root / "live.sqlite"
            book = root / "methods.xlsx"

            def current(topic):
                page, = [w for w in desktop.findChildren(Practice) if w.isVisible()]
                self.assertEqual(page.topic, topic)
                return page

            def advance(page, count):
                for i in range(count):
                    self.assertEqual(page.step, i, page.message.text())
                    if page.lesson[i].answer:
                        page.skip_step()
                    else:
                        page.perform(i)

            with patch.object(lessons, "training_folder", return_value=root / "practice"), \
                 patch.object(QFileDialog, "getExistingDirectory", return_value=folder), \
                 patch.object(QFileDialog, "getSaveFileName", return_value=(str(book), "")), \
                 patch.object(QFileDialog, "getOpenFileName", side_effect=lambda *a: (a[2], "")), \
                 patch.object(Practice, "offer_open") as opened:
                launch(desktop, "methods")
                advance(current("methods"), 8)
                self.assertTrue(lessons.method_drafts.read_book(book))
                advance(current("plan"), 8)
                self.assertEqual(opened.call_count, 2)
                page = current("results")
                advance(page, 5)
                self.assertEqual(page.step, 5, page.message.text())
                path = Path(page.saved["path"])
                page.close()
                launch(desktop, "results")
                page = current("results")
                self.assertEqual(page.step, 5)
                path.write_bytes(path.read_bytes() + b" ")
                page.perform(5)
                self.assertEqual(page.step, 4)
                for i in (4, 5, 6):
                    page.perform(i)
                self.assertIn("Квитанция", page.result.text())
                self.assertEqual(page.table.topLevelItemCount(), 6)
                self.assertFalse(desktop.path.exists())
                page.complete()
                launch(desktop, "results")
                page = current("results")
                page.targets[0].setCurrentIndex(1)
                page.targets[0].activated.emit(1)
                with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
                    page.targets[1].click()
                self.assertTrue(page.saved["manual"])
                page.targets[2].setCurrentIndex(2)
                page.targets[2].activated.emit(2)
                page.targets[3].setText("5")
                page.targets[3].returnPressed.emit()
                self.assertEqual(page.step, 3)
                page.targets[3].setText("6")
                page.targets[3].returnPressed.emit()
                for i in (4, 5, 6):
                    page.targets[i].click()
                self.assertIn("Квитанция", page.result.text())
                page.complete()
                desktop.close()
                app.processEvents()

    def test_two_installations(self):
        from contextlib import closing
        from PySide6.QtCore import QTimer
        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as folder:
            root = Path(folder)
            desktop = QWidget()
            desktop.guard = lambda f: f()
            desktop.settings = QSettings(str(root / "test.ini"), QSettings.IniFormat)
            desktop.path = root / "live.sqlite"
            with patch.object(lessons, "training_folder", return_value=root / "practice"), \
                 patch.object(QFileDialog, "getExistingDirectory", return_value=folder), \
                 patch.object(QFileDialog, "getOpenFileName", side_effect=lambda *a: (a[2], "")):
                launch(desktop, "team")
                page = desktop.findChild(Practice)
                for i in range(4):
                    box = page.targets[i]
                    box.setCurrentText(page.lesson[i].answer)
                    box.activated.emit(box.currentIndex())
                page.targets[4].click()
                self.assertEqual(page.step, 5, page.message.text())
                self.assertNotEqual(page.data, page.partner_db)
                def accept():
                    dialog = app.activeModalWidget()
                    next(b for b in dialog.buttons() if b.text() == "Принять в базу").click()
                QTimer.singleShot(0, lambda: app.activeModalWidget().reject())
                page.targets[5].click()
                self.assertEqual(page.step, 5)
                QTimer.singleShot(0, accept)
                page.targets[5].click()
                self.assertEqual(page.step, 6, page.message.text())
                with closing(lessons.pair.connect(page.partner_db, True)) as db:
                    plan = lessons.team.order(db, page.saved["order"])
                    self.assertEqual(plan["assignment"]["role"], "Исполнитель")
                    self.assertEqual(len(plan["assignment"]["rows"]), 6)
                page.targets[6].click()
                self.assertEqual(page.step, 7, page.message.text())
                page.close()
                launch(desktop, "team")
                page, = [p for p in desktop.findChildren(Practice) if p.isVisible()]
                self.assertEqual(page.step, 7)
                QTimer.singleShot(0, accept)
                page.targets[7].click()
                self.assertTrue(page.saved.get("done"), page.message.text())
                self.assertEqual(len(page.saved["rows"]), 6)
                self.assertFalse(desktop.path.exists())
                page.complete()
                desktop.close()
                app.processEvents()
