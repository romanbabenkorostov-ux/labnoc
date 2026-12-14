"""Диалог эксперта на временной копии учебного возврата."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import shutil
import sys

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QComboBox, QDialog, QDialogButtonBox, QLabel, QPlainTextEdit

from labnoc import desktop, odses_dialog, odses_exchange, odses_review, workspace_pair as pair


def verify(sample):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        for suffix in (".sqlite", ".kmz"):
            shutil.copyfile(sample.with_suffix(suffix), root / ("demo" + suffix))
        app = QApplication.instance() or QApplication([])
        window = desktop.Desktop()
        window.settings = QSettings(str(root / "settings.ini"), QSettings.Format.IniFormat)
        window.open_database(root / "demo.sqlite")
        window.section.setCurrentText(odses_exchange.RETURNS)
        window.table.selectRow(0)
        row = window.visible[0]
        assert row[6] == 0 and row[15] == "not_checked"

        def fill(dialog):
            assert "Не назначен" in {label.text() for label in dialog.findChildren(QLabel)}
            status, outcome = dialog.findChildren(QComboBox)
            save = dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok)
            assert not save.isEnabled()
            status.setCurrentIndex(status.findData("valid"))
            outcome.setCurrentIndex(outcome.findData("expert_confirmed"))
            assert not save.isEnabled()
            dialog.findChild(QPlainTextEdit).setPlainText("Протокол измерения")
            assert save.isEnabled()
            return QDialog.Accepted

        with patch.object(odses_review, "require_expert"), patch.object(QDialog, "exec", fill):
            odses_dialog.review(window)
        assert window.visible[0][14:16] == ("valid", "expert_confirmed")
        window.section.setCurrentText(odses_review.HISTORY)
        assert window.visible[0][-2:] == row[-2:]
        with closing(pair.connect(window.path, True)) as db:
            assert pair.contract(db) == (pair.HEAD, True)
        window.settings.sync()
        window.close()
        app.processEvents()


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
