"""Оконная поставка ПочваКонтроля."""
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from zipfile import ZipFile

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from labnoc import ipbs_card, order_return
from labnoc.pilot_records import SECTIONS, records, save_book


class Desktop(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("ПочваКонтроль")
        self.resize(1100, 620)
        self.settings = QSettings("ЛабНОЦ", "ПочваКонтроль")
        self.path = None
        self.rows = []
        layout = QVBoxLayout(self)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        for label, fn in (("Открыть базу", self.choose), ("Принять XLSX", self.receive),
                          ("Выпустить HTML", self.publish), ("Сохранить выборку XLSX", self.save),
                          ("Проверить KMZ", self.map_file)):
            button = QPushButton(label)
            actions.addWidget(button)
            button.clicked.connect(lambda checked=False, action=fn: self.guard(action))
        self.section = QComboBox()
        self.section.addItems([*SECTIONS, "Принятые результаты"])
        layout.addWidget(self.section)
        self.query = QLineEdit()
        self.query.setPlaceholderText("Поиск по текущему разделу")
        layout.addWidget(self.query)
        self.table = QTableWidget()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        layout.addWidget(self.table)
        self.status = QLabel("Откройте рабочую базу SQLite")
        layout.addWidget(self.status)
        self.section.currentTextChanged.connect(lambda: self.guard(self.refresh))
        self.query.textChanged.connect(self.filter)

    def guard(self, action):
        try:
            action()
        except Exception as exc:
            QMessageBox.warning(self, "ПочваКонтроль", str(exc))

    def open_database(self, path):
        if not path.is_file():
            raise ValueError("Файл базы отсутствует")
        self.path = path
        self.refresh()
        self.settings.setValue("database", str(path.resolve()))

    def choose(self):
        name, _ = QFileDialog.getOpenFileName(self, "Рабочая база", "", "SQLite (*.sqlite *.db)")
        if name:
            self.open_database(Path(name))

    def refresh(self):
        if not self.path:
            return
        if self.section.currentText() in SECTIONS:
            self.headers, self.rows = records(self.path, self.section.currentText())
        else:
            with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                self.headers = ("Книга", "Ячейка", "Значение", "Квитанция")
                self.rows = [(name, f"D{pos}", json.loads(value), receipt) for name, pos, value, receipt in
                             db.execute("SELECT r.filename,v.row_number,v.value_json,r.id FROM order_return r "
                                        "JOIN returned_row v ON r.id=v.receipt ORDER BY r.recorded,v.row_number")]
        self.filter()

    def filter(self):
        if not self.path:
            return
        text = self.query.text().casefold().strip()
        self.visible = [row for row in self.rows if any(text in str(v).casefold() for v in row)]
        self.table.setColumnCount(len(self.headers))
        self.table.setHorizontalHeaderLabels(self.headers)
        self.table.setRowCount(len(self.visible))
        for i, row in enumerate(self.visible):
            for j, value in enumerate(row):
                self.table.setItem(i, j, QTableWidgetItem("" if value is None else str(value)))
        self.status.setText(f"{self.path}   Строк: {len(self.visible)}")

    def require_db(self):
        if not self.path:
            raise ValueError("Сначала откройте рабочую базу SQLite")

    def receive(self):
        self.require_db()
        name, _ = QFileDialog.getOpenFileName(self, "Заполненное задание", "", "Excel (*.xlsx)")
        if name:
            receipt = order_return.receive(self.path, Path(name))
            self.section.setCurrentText("Принятые результаты")
            self.query.clear()
            self.refresh()
            self.status.setText(f"Принят возврат · {receipt}")

    def publish(self):
        self.require_db()
        i = self.table.currentRow()
        if self.section.currentText() != SECTIONS[0] or i < 0:
            raise ValueError("Выберите строку в разделе ИПБС 2024")
        name, _ = QFileDialog.getSaveFileName(self, "Карточка редакции", "ipbs.html", "HTML (*.html)")
        if name:
            ipbs_card.export(self.path, self.visible[i][-1], Path(name))
            self.status.setText(name)

    def save(self):
        self.require_db()
        name, _ = QFileDialog.getSaveFileName(self, "Сохранить выборку", "selection.xlsx", "Excel (*.xlsx)")
        if name:
            if Path(name).suffix.lower() != ".xlsx":
                raise ValueError("Выберите файл .xlsx")
            save_book(Path(name), self.headers, self.visible)

    def map_file(self):
        self.require_db()
        name, _ = QFileDialog.getOpenFileName(self, "Архив карты", str(self.path.parent), "KMZ (*.kmz)")
        if name:
            with ZipFile(name) as archive:
                if not any(n.lower().endswith(".kml") for n in archive.namelist()) or archive.testzip():
                    raise ValueError("Проверьте содержимое KMZ")
            self.status.setText(f"Архив карты доступен · {name}")


def main():
    app = QApplication(sys.argv)
    window = Desktop()
    if len(sys.argv) == 3 and sys.argv[1] in ("--verify-package", "--verify-restart"):
        from checks.desktop_smoke import run
        window.settings = QSettings(str(Path(sys.argv[2]) / "settings.ini"), QSettings.Format.IniFormat)
        window.show()
        app.processEvents()
        run(window, sys.argv[2], sys.argv[1] == "--verify-restart")
        return
    saved = window.settings.value("database")
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(saved) if saved else None
    if path and path.is_file():
        window.guard(lambda: window.open_database(path))
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
