"""Выдача, приём HTML и выбор версии в окнах координатора."""
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import Qt, QSettings
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFileDialog, QLineEdit, QMessageBox,
                               QPushButton, QTableWidget)

from checks import verify_odses_team
from labnoc import odses_exchange as exchange, odses_transfer as transfer
from labnoc.desktop import Desktop


class TeamWindow(TestCase):
    def test_conflict(self):
        sample = verify_odses_team.Team()
        sample.setUp()
        self.addCleanup(sample.doCleanups)
        app = QApplication.instance() or QApplication([])
        window = Desktop()
        self.addCleanup(window.close)
        window.settings = QSettings(str(sample.folder / "test.ini"), QSettings.IniFormat)
        window.open_database(sample.path)

        def inspect(dialog):
            dialog.show()
            app.processEvents()
            grid = dialog.findChild(QTableWidget)
            fields = dialog.findChildren(QLineEdit)
            if not issued:
                grid.item(0, 0).setCheckState(Qt.Checked)
                fields[0].setText("Участник")
                fields[1].setText(sample.person)
                label = "Выдать отмеченные"
            else:
                self.assertEqual(grid.item(0, 2).text(), "Расхождение")
                person, choice = dialog.findChildren(QComboBox)
                person.setCurrentIndex(person.findData(sample.person))
                choice.setCurrentIndex(0)
                fields[-1].setText("Сверено с журналом")
                label = "Записать решение"
            next(b for b in dialog.findChildren(QPushButton) if b.text().startswith(label)).click()
            self.assertEqual(dialog.result(), QDialog.Accepted)
            return dialog.result()

        def approve(box):
            self.assertIn("Совпадает — 1", box.informativeText())
            next(b for b in box.buttons() if b.text() == "Принять в базу").click()

        def team():
            window.browse(exchange.ORDERS)
            window.table.selectRow(0)
            with patch.object(QFileDialog, "getExistingDirectory", return_value=str(sample.folder)), \
                    patch.object(QDialog, "exec", inspect):
                window.team_button.click()

        with patch.object(QMessageBox, "warning") as warn:
            issued = False
            team()
            warn.assert_not_called()
            part, = [p for p in sample.folder.glob("*.xlsx") if p != sample.file]
            issued = True
            sample.fill(part, 3)
            digest = exchange.receive(sample.path, part)
            html = sample.folder / "result.html"
            html.write_bytes(transfer.export(sample.path, digest))
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(html), "")), \
                    patch.object(QMessageBox, "exec", approve):
                window.check_book(guided=True)
            self.assertEqual(window.visible[0][-1], digest)
            sample.fill(part, 4)
            exchange.receive(sample.path, part)
            team()
            warn.assert_not_called()
            self.assertEqual(len(sample.state()[sample.keys[0]]["history"]), 1)
