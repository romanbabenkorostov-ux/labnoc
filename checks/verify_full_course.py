"""Сквозной курс. Пройти каждое действие, без пропусков и изменения рабочей базы."""
from contextlib import closing
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QFileDialog, QComboBox, QLineEdit,
                               QPushButton, QWizard, QDialogButtonBox)
from labnoc import sfedu_lessons as lessons, workspace_pair as pair
from labnoc.desktop import Desktop
from labnoc.sfedu_practice import Practice, PICKS
from labnoc.sfedu_dialog import ARCHIVE_NAME


class FullCourse(unittest.TestCase):
    @unittest.skipUnless(os.getenv("SFEDU_DEC25"), "Нужен архив от 25 декабря")
    def test_all_stages(self):
        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"SFEDU").mkdir()
            shutil.copyfile(os.environ["SFEDU_DEC25"], root/"SFEDU"/ARCHIVE_NAME)
            window = Desktop()
            window.settings = QSettings(str(root/"settings.ini"), QSettings.IniFormat)
            window.path = pair.discover(root/"work")
            before = pair.filehash(window.path)
            window.show()
            window.first_screen()
            home = window.start
            home.tasks.click()
            self.assertTrue(window.first.isVisible())
            window.back.click()
            self.assertIs(window.pages.currentWidget(), home)
            home.tasks.click()
            window.questions.show_topic("archive")
            window.first.click()
            self.assertIs(window.pages.currentWidget(), home)

            def page():
                app.processEvents()
                current, = [w for w in window.findChildren(Practice) if w.isVisible()]
                self.assertFalse(current.environment.isEnabled())
                self.assertFalse(current.skip.isVisible())
                current.start_walk.click()
                return current

            def answer(p, i, value=None):
                self.assertEqual(p.step, i, p.message.text())
                widget = p.targets[i]
                self.assertTrue(widget.isEnabled(), (p.topic, i))
                if isinstance(widget, QComboBox):
                    widget.setCurrentText(value or p.lesson[i].answer)
                    widget.activated.emit(widget.currentIndex())
                elif isinstance(widget, QLineEdit):
                    widget.setText(value or p.lesson[i].answer)
                    QTest.keyClick(widget, Qt.Key_Return)
                else:
                    widget.click()

            def button(text):
                return next(b for b in app.activeModalWidget().findChildren(QPushButton) if b.text()==text)

            def accept():
                button("Принять в базу").click()

            def wizard():
                dialog = app.activeModalWidget()
                for _ in range(3):
                    dialog.next()
                dialog.button(QWizard.FinishButton).click()

            def confirm():
                QTimer.singleShot(100, wizard)
                button("Создать черновик").click()

            def request():
                dialog = app.activeModalWidget()
                button("Учебный пример коллег · Рассвет").click()
                QTimer.singleShot(0, confirm)
                button("Взять в работу…").click()
                if dialog.isVisible():
                    dialog.reject()

            def publish():
                ok = app.activeModalWidget().findChild(QDialogButtonBox).button(QDialogButtonBox.Ok)
                ok.click()
                ok.click()

            def graph():
                app.activeModalWidget().findChild(QLineEdit).setText("Учебный пример")
                button("Сохранить в граф без доказательных связей").click()

            def analyze():
                dlg = app.activeModalWidget()
                for name in ("Сопоставить предложения", "Сохранить для ИИ…", "Учебный ответ ИИ", "Проверить JSON"):
                    button(name).click()
                QTimer.singleShot(0, graph)
                button("Создать гипотезу…").click()
                if dlg.isVisible():
                    dlg.reject()

            def guide():
                button("Полный учебный маршрут Ф2 · пройти все 7 этапов").click()

            with patch.object(lessons, "training_folder", return_value=root/"practice"), \
                 patch("labnoc.desktop.app_folder", return_value=root), \
                 patch.object(QFileDialog, "getExistingDirectory", return_value=tmp), \
                 patch.object(QFileDialog, "getOpenFileName", side_effect=lambda *a: (a[2], "")), \
                 patch.object(QFileDialog, "getSaveFileName", side_effect=[
                     (str(root/n), "") for n in ("methods.xlsx", "f2.xlsx", "f2.html", "ad.json")]), \
                 patch.object(Practice, "offer_open"):
                from labnoc import user_guide
                QTimer.singleShot(0, guide)
                user_guide.show(window)
                first = page()
                answer(first, 0)
                first.leave.click()
                self.assertEqual(home.index, 0)
                for stage in range(6):
                    self.assertEqual(home.index, stage)
                    home.run.click()
                    p = page()
                    if stage == 0:
                        self.assertEqual(p.step, 1)
                    if stage == 4:
                        for i in range(14):
                            if i == 12:
                                QTimer.singleShot(0, publish)
                            if i == 13:
                                QTimer.singleShot(0, request)
                            answer(p, i, {**PICKS, 5:"0,31", 8:"Учебный пример"}.get(i))
                    else:
                        for i in range(p.step, len(p.lesson)):
                            if stage == 3 and i in (5, 7):
                                QTimer.singleShot(0, accept)
                            if stage in (2, 5) and i == 6:
                                self.assertFalse(p.course_ready())
                            answer(p, i)
                        if stage in (2, 3, 5):
                            self.assertTrue(p.course_ready(), p.message.text())
                            self.assertEqual(len(p.saved["rows"]), 6)
                            p.finish.click()
                    self.assertEqual(home.index, stage + 1)
                    self.assertIs(window.pages.currentWidget(), home)
                QTimer.singleShot(0, analyze)
                home.run.click()
                self.assertEqual(home.index, 7)
                self.assertTrue((home.folder/"Ф2.ai.md").is_file())
                with closing(pair.connect(pair.discover(home.folder/"graph"), True)) as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM sfedu_analysis").fetchone()[0], 1)
                for n in ("methods.xlsx", "f2.xlsx", "f2.html", "ad.json", "ad.ai.md"):
                    self.assertTrue((root/n).is_file())
                self.assertEqual(pair.filehash(window.path), before)
            window.close()
            app.processEvents()
