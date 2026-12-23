"""Выпуск в окне и подтверждение переноса в чистой базе."""
from contextlib import closing
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import Qt, QSettings
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QLineEdit, QListWidget,
                               QMessageBox, QPushButton, QCheckBox, QComboBox, QPlainTextEdit)

from checks import verify_odses_team
from checks.verify_research_release import scenario
from checks.verify_research_changes import correct
from labnoc import research_release
from labnoc import odses_exchange as exchange, odses_team_dialog, workspace_pair as pair
from labnoc.desktop import Desktop


class ResearchWindow(TestCase):
    def test_revision(self):
        sample = verify_odses_team.Team()
        sample.setUp()
        self.addCleanup(sample.doCleanups)
        values, selected = scenario(sample)
        previous, raw = research_release.publish(sample.path, values, selected)
        corrected = correct(sample)
        app = QApplication.instance() or QApplication([])
        window = Desktop()
        self.addCleanup(window.close)
        window.settings = QSettings(str(sample.folder / "test.ini"), QSettings.IniFormat)
        window.open_database(sample.path)
        window.browse(exchange.RETURNS)
        seen = []

        def inspect(dialog):
            dialog.show()
            app.processEvents()
            preview = dialog.findChild(QPlainTextEdit)
            if preview:
                seen.append(preview.toPlainText())
                return QDialog.Rejected if len(seen) == 2 else QDialog.Accepted
            dialog.findChild(QComboBox).setCurrentIndex(1)
            buttons = dialog.findChildren(QPushButton)
            next(b for b in buttons if b.text().startswith("Проверить возвраты")).click()
            choices = dialog.findChild(QListWidget)
            for i in range(choices.count()):
                item = choices.item(i)
                digest = item.data(Qt.UserRole)[0]
                if digest == selected[0][0]:
                    item.setCheckState(Qt.Unchecked)
                if digest == corrected:
                    item.setCheckState(Qt.Checked)
            synthesis = next(f for f in dialog.findChildren(QLineEdit) if f.accessibleName() == "Синтез результатов")
            synthesis.setText("Разность 48 мг/кг после сверки.")
            publish = next(b for b in buttons if b.text().startswith("Зафиксировать"))
            publish.click()
            self.assertFalse(list(sample.folder.glob("*.html")))
            publish.click()
            return dialog.result()

        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(sample.folder)), \
                patch.object(QDialog, "exec", inspect), patch.object(QMessageBox, "warning") as warn:
            window.research_button.click()
            warn.assert_not_called()
        self.assertIn("15,8", seen[0])
        self.assertIn("Разность 48", seen[1])
        self.assertIn("10,9", seen[1])
        self.assertEqual(seen[1], seen[2])
        card, = sample.folder.glob("*.html")
        self.assertEqual(research_release.unpack(card.read_bytes())["previous"], previous)
        with closing(pair.connect(sample.path, True)) as db:
            self.assertEqual(research_release.archive(db, previous)[0], raw)
            self.assertEqual(db.execute("SELECT count(*) FROM research_release").fetchone()[0], 2)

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
