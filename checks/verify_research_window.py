"""Выпуск в окне и подтверждение переноса в чистой базе."""
from contextlib import closing
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import Qt, QSettings
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QLineEdit, QListWidget,
                               QMessageBox, QPushButton, QCheckBox)

from checks import verify_odses_team
from checks.verify_research_release import scenario
from labnoc import odses_exchange as exchange, odses_team_dialog, workspace_pair as pair
from labnoc.desktop import Desktop


class ResearchWindow(TestCase):
    def test_release(self):
        sample = verify_odses_team.Team()
        sample.setUp()
        self.addCleanup(sample.doCleanups)
        values, _ = scenario(sample)
        app = QApplication.instance() or QApplication([])
        window = Desktop()
        self.addCleanup(window.close)
        window.settings = QSettings(str(sample.folder / "test.ini"), QSettings.IniFormat)
        window.open_database(sample.path)
        window.browse(exchange.RETURNS)

        def inspect(dialog):
            dialog.show()
            app.processEvents()
            choices = dialog.findChild(QListWidget)
            self.assertEqual(choices.count(), 2)
            for i in range(2):
                choices.item(i).setCheckState(Qt.Checked)
            for field in dialog.findChildren(QLineEdit):
                field.setText(values[field.accessibleName()])
            dialog.findChild(QCheckBox).setChecked(True)
            next(b for b in dialog.findChildren(QPushButton) if b.text().startswith("Зафиксировать")).click()
            return dialog.result()

        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(sample.folder)), \
                patch.object(QDialog, "exec", inspect), patch.object(QMessageBox, "warning") as warn:
            window.research_button.click()
            warn.assert_not_called()
        card, = sample.folder.glob("*.html")
        hub = pair.discover(sample.folder / "hub")
        window.open_database(hub)

        def confirm(box):
            self.assertIn("Новых строк — 2", box.informativeText())
            next(b for b in box.buttons() if b.text() == "Принять в архив").click()

        with patch.object(QMessageBox, "exec", confirm):
            odses_team_dialog.import_card(window, card, True)
        with closing(pair.connect(hub, True)) as db:
            self.assertEqual(db.execute("SELECT html FROM research_release").fetchone()[0], card.read_bytes())
            self.assertFalse(db.execute("SELECT * FROM odses_receipt").fetchall())
