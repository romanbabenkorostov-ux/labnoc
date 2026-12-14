"""Проверка клавиатуры на учебном возврате ODSES без видимых окон."""
from unittest.mock import patch

from PySide6.QtCore import Qt, QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QLineEdit,
                               QMessageBox, QPlainTextEdit, QTextBrowser)

from labnoc.desktop import Desktop
from labnoc import odses_exchange


def verify(sample):
    app = QApplication.instance() or QApplication([])
    window = Desktop()
    window.settings = QSettings(str(sample.root / "test.ini"), QSettings.IniFormat)
    target = sample.root / "Отчёт.html"

    def press(panel, key, modifier=Qt.NoModifier):
        QTest.keyClick(panel.focusWidget(), key, modifier)
        app.processEvents()
        return panel.focusWidget()

    def inspect(dialog):
        dialog.setAttribute(Qt.WA_DontShowOnScreen)
        dialog.show()
        app.processEvents()
        dialog.resize(800, 490)
        app.processEvents()
        assert dialog.findChild(QTextBrowser).height() >= 80
        if app.platformName() == "windows":
            assert dialog.width() <= 800 and dialog.height() <= 490
        assert isinstance(dialog.focusWidget(), QComboBox), dialog.focusWidget()
        press(dialog, Qt.Key_End)
        assert isinstance(press(dialog, Qt.Key_Tab), QPlainTextEdit)
        QTest.keyClicks(dialog.focusWidget(), "Repeat")
        assert isinstance(press(dialog, Qt.Key_Tab), QLineEdit)
        QTest.keyClicks(dialog.focusWidget(), "Test")
        assert press(dialog, Qt.Key_Tab).text() == "Записать вывод"
        assert press(dialog, Qt.Key_Space).text() == "Сохранить отчёт HTML…"
        press(dialog, Qt.Key_Space)
        press(dialog, Qt.Key_Escape)
        assert not dialog.isVisible()
        return QDialog.Rejected

    try:
        sample.book("Гипотеза")
        window.setAttribute(Qt.WA_DontShowOnScreen)
        window.open_database(sample.path)
        window.show()
        window.browse(odses_exchange.RETURNS)
        app.processEvents()
        window.resize(800, 490)
        app.processEvents()
        if app.platformName() == "windows":
            assert window.width() <= 800 and window.height() <= 490
        assert window.focusWidget() == window.query
        assert press(window, Qt.Key_Tab) == window.table
        press(window, Qt.Key_End)
        press(window, Qt.Key_Down)
        assert window.table.currentRow() == 1
        for _ in range(8):
            if press(window, Qt.Key_Backtab, Qt.ShiftModifier) == window.conclusion_button:
                break
        assert window.focusWidget() == window.conclusion_button
        with patch.object(QMessageBox, "warning") as warn, patch.object(QDialog, "exec", inspect), \
             patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "")):
            press(window, Qt.Key_Space)
            warn.assert_not_called()
        assert "Repeat" in target.read_text("utf8")
    finally:
        window.close()
