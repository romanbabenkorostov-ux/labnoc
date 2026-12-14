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
        window.browse(odses_exchange.ORDERS)
        order = next(i for i, record in enumerate(window.visible) if record[1] == "Тест")
        window.table.selectRow(order)
        uid = window.visible[order][-1]
        window.show_results()
        assert window.section.currentText() == odses_exchange.RETURNS
        assert window.result_scope.currentData() == uid and len(window.visible) == 6
        assert window.table.currentRow() == 0
        row = window.visible[0]
        assert row[6] == 0 and row[15] == "not_checked"
        assert window.table.item(0, 1).text() == "0"
        assert window.table.item(5, 1).text() == "Пропуск"
        assert window.table.item(0, 7).text() == "Без решения"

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
        with patch.object(odses_review, "require_expert"):
            odses_review.decide(window.path, row[-1], row[-2], 1, "suspect", "rejected", "Нужна сверка")
        try:
            odses_dialog.review(window)
        except ValueError as exc:
            assert "Список обновлён" in str(exc)
        else:
            raise AssertionError("Открылась устаревшая версия")
        window.table.selectRow(0)

        def versions(dialog):
            dialog.restart()
            preview = dialog.currentPage().findChild(QPlainTextEdit).toPlainText()
            assert preview.index("Нужна сверка") < preview.index("Протокол измерения")
            assert "версия 2" in preview and "версия 1" in preview
            return QDialog.Rejected

        with patch.object(odses_review, "require_expert", side_effect=PermissionError), \
                patch.object(QWizard, "exec", versions):
            odses_dialog.review(window)
        window.query.setText("Сомнительно")
        assert len(window.visible) == 1 and window.visible[0][-2:] == row[-2:]
        window.query.clear()
        window.pending.setChecked(True)
        assert window.result_scope.currentData() == uid and len(window.visible) == 5
        window.select_scope(row[-1])
        assert len(window.visible) == 5
        window.query.setText("!D3")
        assert len(window.visible) == 1
        window.table.selectRow(0)
        with patch.object(odses_review, "require_expert"), patch.object(QWizard, "exec", fill):
            odses_dialog.review(window)
        assert window.table.currentRow() == -1
        assert "больше нет" in window.status.text()
        window.section.setCurrentText(odses_review.HISTORY)
        assert len(window.visible) == 3 and row[-2:] in [r[-2:] for r in window.visible]
        with closing(pair.connect(window.path, True)) as db:
            assert pair.contract(db) == (pair.HEAD, True)
        from openpyxl import load_workbook
        from labnoc.pilot_records import save_book

        with closing(pair.connect(window.path, True)) as db:
            content, = db.execute("SELECT workbook FROM odses_receipt WHERE digest=?", (row[-1],)).fetchone()
        book_path = root / "Повтор.xlsx"
        book_path.write_bytes(content)
        with closing(load_workbook(book_path)) as book:
            book[odses_exchange.REACTION]["D2"] = 42
            book.save(book_path)
        second = odses_exchange.receive(window.path, book_path)
        window.browse(odses_exchange.RETURNS)
        window.select_scope(uid)
        assert len(window.visible) == 12
        window.pending.setChecked(True)
        assert len(window.visible) == 10
        window.select_scope(second)
        assert len(window.visible) == 6 and all(r[-1] == second for r in window.visible)
        target = root / "Выборка.xlsx"
        save_book(target, window.headers, window.visible)
        with closing(load_workbook(target)) as book:
            assert list(book.active.values) == [window.headers, *window.visible]
        window.select_scope(row[-1])
        assert len(window.visible) == 4 and all(r[-1] == row[-1] for r in window.visible)
        window.settings.sync()
        window.close()
        app.processEvents()


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
