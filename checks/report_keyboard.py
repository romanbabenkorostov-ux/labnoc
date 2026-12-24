"""Проверка клавиатуры на учебном возврате ODSES без видимых окон."""
from unittest.mock import patch

from PySide6.QtCore import Qt, QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QLineEdit,
                               QMessageBox, QPlainTextEdit, QPushButton, QTextBrowser, QWizard)

from labnoc.desktop import Desktop
from labnoc import odses_exchange


def compare_in_window(sample, *, missing=False):
    from openpyxl import load_workbook
    from labnoc import odses_dialog

    app = QApplication.instance() or QApplication([])
    target = sample.root / "Сравнение.html"
    values = {"Проект": "K-01", "Постановщик": "А", "Исполнитель": "Б", "Цель опыта": "Сравнить калий",
              "Показатель": "Калий", "Единица": "мг/кг", "Методика": "M1", "Условия опыта": "Почва",
              "Что меняется в опыте": "Обработка", "Варианты": "Фон\nНК"}

    def fill(dialog):
        dialog.show()
        for field in dialog.findChildren(QLineEdit) + dialog.findChildren(QPlainTextEdit):
            value = values.get(field.accessibleName())
            if value is not None:
                if isinstance(field, QLineEdit):
                    field.setText(value)
                else:
                    field.setPlainText(value)
        for _ in range(len(dialog.pageIds()) - 1):
            dialog.next()
        assert dialog.currentPage().isFinalPage() and dialog.currentPage().isComplete()
        dialog.accept()
        return dialog.result()

    def accept(box):
        next(b for b in box.buttons() if b.text() == "Принять в базу").click()

    def inspect(dialog):
        browser = dialog.findChild(QTextBrowser)
        if not target.exists():
            if not missing:
                base = dialog.findChildren(QComboBox)[0]
                base.setCurrentText("НК")
                assert "ниже на 33" in browser.toPlainText()
                base.setCurrentText("Фон")
                assert "выше на 33" in browser.toPlainText()
            dialog.findChild(QPlainTextEdit).setPlainText("Учебный ответ")
            dialog.findChild(QLineEdit).setText("Автор")
            for label in ("Записать вывод", "Сохранить отчёт HTML…"):
                next(b for b in dialog.findChildren(QPushButton) if b.text() == label).click()
        assert "Учебный ответ" in browser.toPlainText()
        assert ("Нет пробы" if missing else "10,9") in browser.toPlainText()
        assert "Черновик сравнения" not in browser.toPlainText()
        return QDialog.Rejected

    for run in range(2):
        window = Desktop()
        window.settings = QSettings(str(sample.root / "compare.ini"), QSettings.IniFormat)
        try:
            window.open_database(sample.path)
            with patch.object(QMessageBox, "warning", side_effect=AssertionError):
                if not run:
                    with patch.object(QWizard, "exec", fill), patch.object(
                            QFileDialog, "getExistingDirectory", return_value=str(sample.root)):
                        odses_dialog.search(window)
                        window.issue_button.click()
                    path, = sample.root.glob("*.xlsx")
                    book = load_workbook(path)
                    book[odses_exchange.ENVIRONMENT]["C2"] = "Почва"
                    book[odses_exchange.REACTION]["D2"] = 0 if missing else 303
                    if missing:
                        book[odses_exchange.REACTION]["E3"] = "Нет пробы"
                    else:
                        book[odses_exchange.REACTION]["D3"] = 336
                    book.save(path)
                    book.close()
                    with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")), \
                         patch.object(QMessageBox, "exec", accept):
                        window.check_book(guided=True)
                else:
                    window.browse(odses_exchange.RETURNS)
                assert len(window.visible) == 2
                window.table.selectRow(0)
                with patch.object(QDialog, "exec", inspect), patch.object(
                        QFileDialog, "getSaveFileName", return_value=(str(target), "")):
                    odses_dialog.conclusion(window)
                html = target.read_text("utf8")
                if missing:
                    assert "<td>0</td>" in html and "Пропуск" in html and "Нет пробы" in html
                    assert "Относительное различие" not in html
                else:
                    assert "10,9" in html and 'href="#sources"' in html
        finally:
            window.close()
            app.processEvents()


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
