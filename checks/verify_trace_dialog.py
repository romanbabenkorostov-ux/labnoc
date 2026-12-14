"""Проверка вкладок ODSES на базе с декабрьским пакетом. Рабочая пара открывается для чтения."""
from contextlib import closing
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openpyxl import load_workbook
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox, QPushButton, QTabWidget

from labnoc import desktop, equipment, odses_trace, pilot_records


def verify(database):
    app = QApplication.instance() or QApplication([])
    with TemporaryDirectory() as tmp:
        window = desktop.Desktop()
        window.settings = QSettings(str(Path(tmp) / "settings.ini"), QSettings.Format.IniFormat)
        window.path = database
        cases = [(equipment.PASSPORTS, "LABNOC", (0, 0, 14)),
                 (equipment.PASSPORTS, "1.5.3", (45, 27, 1)),
                 (pilot_records.SUMMARIES, "o:182", (1, 3, 1)),
                 (pilot_records.THRESHOLDS, "", (1, 0, 1)),
                 (odses_trace.OBSERVATIONS, "Расчётное", (1, 0, 1)),
                 ("ODSES · Профили среды", "c:2025.big:K.NrP", (0, 7, 15)),
                 ("ODSES · Профили среды", "c:3.1.mustard:K.NrP", (0, 0, 1))]
        for section, query, counts in cases:
            window.query.clear()
            window.section.setCurrentText(section)
            window.query.setText(query)
            index = next(i for i, row in enumerate(window.visible)
                         if section != equipment.PASSPORTS or row[0] == query)
            window.table.selectRow(index)
            assert not window.trace_button.isHidden()

            visited = []

            def inspect(dialog):
                tabs = dialog.findChild(QTabWidget)
                assert tabs.currentIndex() == next(i for i, count in enumerate(counts) if count)
                save = dialog.findChild(QPushButton)
                for i, count in enumerate(counts):
                    tabs.setCurrentIndex(i)
                    assert tabs.currentWidget().rowCount() == count
                    assert save.isEnabled() == bool(count)
                    if count:
                        target = Path(tmp) / f"{section}-{query.replace(':', '-')}-{i}.xlsx"
                        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(target), "")):
                            save.click()
                        with closing(load_workbook(target, read_only=True)) as book:
                            assert book["Выборка"].max_row == count + 1
                visited.append(counts)
                return QDialog.Accepted

            with patch.object(QDialog, "exec", inspect), \
                    patch.object(QMessageBox, "warning") as warning:
                window.trace_button.click()
                warning.assert_not_called()
                assert visited == [counts]
            print(section, query, counts)
        window.close()
        app.processEvents()


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
