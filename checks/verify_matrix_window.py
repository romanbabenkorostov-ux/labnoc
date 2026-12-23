"""Выпуск по выбранной пробе и повторное открытие матрицы."""
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import Qt, QSettings
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QFileDialog, QLineEdit, QListWidget,
                               QMessageBox, QPushButton, QTableWidget, QWizard)

from checks import verify_odses_team
from labnoc import odses_dialog, odses_exchange as exchange, odses_profiles
from labnoc.desktop import Desktop


class MatrixWindow(TestCase):
    def test_issue(self):
        sample = verify_odses_team.Team()
        sample.setUp()
        self.addCleanup(sample.doCleanups)
        app = QApplication.instance() or QApplication([])
        window = Desktop()
        self.addCleanup(window.close)
        window.settings = QSettings(str(sample.folder / "test.ini"), QSettings.IniFormat)
        window.open_database(sample.path)
        window.browse(exchange.ORDERS)
        window.table.selectRow(0)
        counts = []

        def inspect(dialog):
            dialog.show()
            app.processEvents()
            grid = dialog.findChild(QTableWidget)
            counts.append(grid.rowCount())
            if len(counts) == 1:
                dialog.findChild(QListWidget).item(1).setCheckState(Qt.Checked)
                for field in dialog.findChildren(QLineEdit):
                    if field.accessibleName() == "Срок наблюдения":
                        field.setText("День 3")
                next(b for b in dialog.findChildren(QPushButton) if b.text().startswith("Выпустить")).click()
            else:
                self.assertEqual(grid.item(2, 5).text(), "2-1")
                self.assertEqual(grid.item(2, 7).text(), "Ожидается")
            return dialog.result()

        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(sample.folder)), \
                patch.object(QDialog, "exec", inspect), patch.object(QMessageBox, "warning") as warn:
            window.matrix_button.click()
            window.matrix_button.click()
            warn.assert_not_called()
        self.assertEqual(counts, [2, 3])

        def wizard(dialog):
            dialog.findChild(QCheckBox).setChecked(True)
            for field in dialog.findChildren(QLineEdit):
                if field.accessibleName() and not field.text():
                    field.setText("Учебный пример")
            return QDialog.Accepted

        def first(dialog):
            self.assertIsNone(dialog.findChild(QTableWidget))
            dialog.findChild(QListWidget).item(0).setCheckState(Qt.Checked)
            for field in dialog.findChildren(QLineEdit):
                if field.accessibleName() == "Срок наблюдения":
                    field.setText("День 1")
            next(b for b in dialog.findChildren(QPushButton) if b.text().startswith("Выпустить")).click()
            return dialog.result()

        window.browse(odses_profiles.HISTORY)
        window.table.selectRow(0)
        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(sample.folder)), \
                patch.object(QWizard, "exec", wizard), patch.object(QDialog, "exec", first), \
                patch.object(QMessageBox, "warning", side_effect=AssertionError):
            odses_dialog.issue(window)
        self.assertEqual(window.section.currentText(), exchange.ORDERS)
        self.assertEqual(window.visible[0][-4], "День 1")
