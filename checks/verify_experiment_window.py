"""Сквозной путь в окне PySide6 на пустой рабочей паре."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QEventLoop,QSettings,QTimer
from PySide6.QtWidgets import QApplication,QFileDialog,QPushButton,QTextBrowser
from checks.desktop_smoke import export_experiment
from labnoc.desktop import Desktop, initialize
from labnoc.user_guide import CENTER
from labnoc.portable_html import pack
from labnoc.workspace_pair import discover


class ExperimentWindow(unittest.TestCase):
    def test_startup_preference(self):
        app = QApplication.instance() or QApplication(sys.argv[:1])
        with TemporaryDirectory() as tmp:
            def launch():
                prefs = QSettings(str(Path(tmp)/"preferences.ini"), QSettings.IniFormat)
                with patch("labnoc.desktop.QSettings", return_value=prefs):
                    window = Desktop()
                window.show_startup_page()
                window.show()
                app.processEvents()
                return window

            window = launch()
            self.assertIs(window.pages.currentWidget(), window.start)
            window.settings.setValue("course/stage", 2)
            window.start.tasks_first.click()
            self.assertIs(window.pages.currentWidget(), window.start)
            window.close()
            window = launch()
            self.assertIs(window.pages.currentWidget(), window.questions)
            self.assertTrue(window.first.isVisible())
            window.first.click()
            self.assertIs(window.pages.currentWidget(), window.start)
            self.assertEqual(window.start.index, 2)
            self.assertTrue(window.start.tasks_first.isChecked())
            window.start.tasks_first.click()
            window.close()
            window = launch()
            self.assertIs(window.pages.currentWidget(), window.start)
            self.assertFalse(window.start.tasks_first.isChecked())
            self.assertEqual(window.start.index, 2)
            window.close()

    def test_center_and_guide(self):
        app = QApplication.instance() or QApplication(sys.argv[:1])
        window = Desktop()
        self.assertIn(CENTER, window.windowTitle())
        button, = [b for b in window.findChildren(QPushButton) if b.text() == "Золотой путь и философия программы"]
        opened = []

        def inspect_dialog():
            dialog = app.activeModalWidget()
            opened.append(dialog.findChild(QTextBrowser).toPlainText())
            dialog.accept()

        QTimer.singleShot(0, inspect_dialog)
        button.click()
        self.assertEqual(len(opened), 1)
        for label in ("Экспорт HTML", "Принять XLSX", "Объединить пару", "ODSES"):
            self.assertIn(label, opened[0])
        window.close()

    def test_correction_keyboard(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QPlainTextEdit
        from labnoc import odses_dialog

        app = QApplication.instance() or QApplication(sys.argv[:1])
        window = Desktop()
        issues = [f"Реакция-эффекты!D{i} — нет результата" for i in range(2, 10)]
        focus = []

        def inspect():
            dialog = app.activeModalWidget()
            report = dialog.findChild(QPlainTextEdit)
            focus.append(report.hasFocus())
            QTest.keyClick(report, Qt.Key_Tab)
            copy = app.focusWidget()
            focus.append(isinstance(copy, QPushButton) and copy.text() == "Скопировать замечания")
            if focus[-1]:
                QTest.keyClick(copy, Qt.Key_Space)
            QTest.keyClick(dialog, Qt.Key_Escape)

        with patch.object(QApplication, "clipboard") as clipboard:
            QTimer.singleShot(100, inspect)
            self.assertFalse(odses_dialog.corrections(window, Path("Книга.xlsx"), issues))
            self.assertEqual(focus, [True, True])
            clipboard.return_value.setText.assert_called_once_with("\n\n".join(issues))
        window.close()

    def test_keyboard_navigation(self):
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        app = QApplication.instance() or QApplication(sys.argv[:1])
        window = Desktop()
        window.show()
        window.activateWindow()
        QTest.qWait(120)
        self.assertIs(window.pages.currentWidget(), window.start)
        window.start.tasks.click()
        for title, _, name in window.questions.routes["home"][2]:
            button = next(b for b in window.questions.widget().findChildren(QPushButton)
                          if b.accessibleName() == title)
            button.setFocus()
            QTest.keyClick(button, Qt.Key.Key_Space)
            QTest.qWait(100)
            self.assertEqual(window.questions.topic, name)
            self.assertTrue(window.questions.widget().isAncestorOf(app.focusWidget()))
            QTest.keyClick(app.focusWidget(), Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)
            QTest.qWait(220)
            self.assertEqual(window.questions.topic, "home")
        window.close()

    def test_split_runtime(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            runtime = root / "runtime"
            seed = runtime / "catalog" / "labnoc.sqlite"
            seed.parent.mkdir(parents=True)
            seed.touch()
            with patch.object(sys, "frozen", True, create=True), patch.object(sys, "_MEIPASS", str(runtime), create=True), patch("labnoc.desktop.bundled_catalog.install") as install:
                initialize(root / "work")
                self.assertEqual(install.call_args.args[1], seed)

    def test_import_find_export(self):
        app=QApplication.instance() or QApplication(sys.argv[:1])
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/"catalog"
            folder.mkdir()
            path=discover(root/"work")
            card=pack("<body><p>Контроль: подвижный фосфор</p><table><tr><td>16.2</td></tr></table>",
                      "result.html","Почвенный опыт",[],[])
            (folder/"result.html").write_bytes(card)
            win=Desktop()
            win.settings=QSettings(str(root/"settings.ini"),QSettings.Format.IniFormat)
            win.open_database(path)
            self.assertEqual(win.section.currentText(),"Опыты")
            for _ in range(2):
                loop=QEventLoop()
                with patch.object(QFileDialog,"getExistingDirectory",return_value=str(folder)):
                    win.load_catalog()
                    win.loader.finished.connect(loop.quit)
                    QTimer.singleShot(30000,loop.quit)
                    loop.exec()
                app.processEvents()
                self.assertEqual(win.table.rowCount(),1)
            (folder/"result.html").unlink()
            exported=root/"chosen.html"
            export_experiment(win,path,"ФОСФОР контроль 16,2","result.html",exported)
            self.assertEqual(exported.read_bytes(),card)
            win.query.setText("нет_такой_записи")
            self.assertEqual(win.table.rowCount(),0)
            win.close()
