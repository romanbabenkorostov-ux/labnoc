"""Диалог эксперта на временной копии учебного возврата."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import shutil
import sys

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QRadioButton, QDialog, QWizard, QPlainTextEdit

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

        window.table.selectAll()
        try:
            odses_dialog.review(window)
        except ValueError as exc:
            assert "одну строку" in str(exc)
        else:
            raise AssertionError("Открылась проверка нескольких строк")
        window.table.selectRow(0)

        def inspect(dialog):
            dialog.restart()
            assert len(dialog.pageIds()) == 1
            assert not dialog.findChildren(QRadioButton)
            assert "Фосфор — 0" in dialog.findChild(QPlainTextEdit).toPlainText()
            return QDialog.Accepted

        with patch.object(odses_review, "require_expert", side_effect=PermissionError), \
                patch.object(QWizard, "exec", inspect):
            odses_dialog.review(window)

        def fill(dialog):
            dialog.restart()
            assert len(dialog.pageIds()) == 3
            source = dialog.currentPage().findChild(QPlainTextEdit).toPlainText()
            assert "План и факт" in source and "Решения эксперта пока нет" in source
            dialog.next()
            page = dialog.currentPage()
            assert not page.isComplete()
            missing = "Пропуск" in source
            if missing:
                assert "Нет пробы" in source
                assert not page.findChild(QRadioButton, "valid")
            page.findChild(QRadioButton, "not_measured" if missing else "valid").click()
            page.findChild(QRadioButton, "expert_confirmed").click()
            reason = next(w for w in page.findChildren(QPlainTextEdit) if not w.isReadOnly())
            reason.setPlainText("   ")
            assert not page.isComplete()
            reason.setPlainText("Протокол измерения")
            assert page.isComplete()
            dialog.next()
            assert "Протокол измерения" in dialog.currentPage().findChild(QPlainTextEdit).toPlainText()
            dialog.back()
            assert page.isComplete()
            dialog.next()
            return QDialog.Rejected if missing else QDialog.Accepted

        with patch.object(odses_review, "require_expert"), patch.object(QWizard, "exec", fill):
            window.table.selectRow(5)
            odses_dialog.review(window)
            with closing(pair.connect(window.path, True)) as db:
                assert not odses_review.history(db)[1]
            window.table.selectRow(0)
            odses_dialog.review(window)
            assert window.table.currentRow() == 1
        assert window.visible[0][14:16] == ("valid", "expert_confirmed")
        window.table.selectRow(0)

        def previous(dialog):
            dialog.restart()
            preview = dialog.currentPage().findChild(QPlainTextEdit).toPlainText()
            assert "Протокол измерения" in preview and "версия 1" in preview
            return QDialog.Rejected

        with patch.object(odses_review, "require_expert", side_effect=PermissionError), \
                patch.object(QWizard, "exec", previous):
            odses_dialog.review(window)
        window.query.setText("!D3")
        assert len(window.visible) == 1
        window.table.selectRow(0)
        with patch.object(odses_review, "require_expert"), patch.object(QWizard, "exec", fill):
            odses_dialog.review(window)
        assert window.table.currentRow() == -1
        assert "больше нет" in window.status.text()
        window.section.setCurrentText(odses_review.HISTORY)
        assert len(window.visible) == 2 and row[-2:] in [r[-2:] for r in window.visible]
        with closing(pair.connect(window.path, True)) as db:
            assert pair.contract(db) == (pair.HEAD, True)
        window.settings.sync()
        window.close()
        app.processEvents()


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
