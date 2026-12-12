"""Оконная поставка ПочваКонтроля."""
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
import traceback

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (QApplication, QComboBox, QInputDialog, QFileDialog, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from labnoc import ipbs_card, order_return, workspace_pair as pairs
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
                          ("Объединить пару", self.merge_pair), ("Версии", self.versions),
                          ("Рисунки", self.view_picture), ("Добавить рисунок", self.picture), ("Проверить KMZ", self.map_file)):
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
        self.path = pairs.adopt(path)
        self.refresh()
        self.settings.setValue("database", str(self.path.resolve()))
        self.settings.setValue("installation", str(app_folder().resolve()))

    def choose(self):
        name, _ = QFileDialog.getOpenFileName(self, "Рабочая база", "", "Пара (*.sqlite *.db *.sqlite3 *.kmz)")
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
        pairs.finish(self.path)
        self.status.setText(f"Архив карты доступен · {self.path.with_suffix('.kmz')}")

    def picture(self):
        self.require_db()
        name,_ = QFileDialog.getOpenFileName(self,"Добавить рисунок","","Рисунки (*.png *.jpg *.jpeg *.svg *.gif *.webp)")
        if name:
            pairs.add_picture(self.path,Path(name))
            self.map_file()

    def view_picture(self):
        from zipfile import ZipFile
        from PySide6.QtGui import QPixmap
        self.require_db()
        with ZipFile(self.path.with_suffix(".kmz")) as z:
            names=[n for n in z.namelist() if not n.startswith(pairs.PREFIX)
                   and Path(n).suffix.lower() in (".png",".jpg",".jpeg",".svg",".gif",".webp")]
            if not names:
                self.status.setText("В рабочем KMZ пока нет рисунков")
                return
            name,ok=QInputDialog.getItem(self,"Рисунки и графики","Файл",names,0,False)
            if ok:
                image=QPixmap()
                if not image.loadFromData(z.read(name)):
                    raise ValueError("Формат рисунка не поддерживается")
                from PySide6.QtCore import Qt
                dialog=QMessageBox(self)
                dialog.setWindowTitle(name)
                dialog.setIconPixmap(image.scaled(800,600,Qt.AspectRatioMode.KeepAspectRatio))
                dialog.exec()

    def merge_pair(self):
        self.require_db()
        name,_ = QFileDialog.getOpenFileName(self,"Принять другую группу","","Пара (*.sqlite *.sqlite3 *.db *.kmz)")
        if name:
            added = pairs.merge(self.path,Path(name))
            self.refresh()
            self.status.setText(f"Принято новых версий: {added}. Просмотр расхождений — «Версии».")

    def versions(self):
        self.require_db()
        rows = pairs.conflicts(self.path)
        if not rows:
            self.status.setText("Расхождений между версиями нет")
            return
        labels = [f"{'✓ ' if active else ''}{t} · {k} · {h[:12]} · {origin}"
                  for t,k,h,origin,active in rows]
        label,ok = QInputDialog.getItem(self,"Версии данных и рисунков","Выберите действующую версию",
                                        labels,0,False)
        if ok:
            t,k,h,_,_ = rows[labels.index(label)]
            detail = pairs.describe(self.path,t,k,h)
            if QMessageBox.question(self,"Применить версию",detail)==QMessageBox.StandardButton.Yes:
                pairs.choose(self.path,t,k,h)
                self.refresh()


def app_folder():
    return Path(sys.executable).parent if getattr(sys,"frozen",False) else Path.cwd()


def initialize():
    path = pairs.discover(app_folder())
    return path


def main():
    if sys.argv[1:2] == ["--init-workspace"]:
        try:
            folder=Path(sys.argv[2]) if len(sys.argv)==3 else app_folder()
            pairs.discover(folder)
        except Exception:
            (folder/"init-error.txt").write_text(traceback.format_exc(),"utf8")
            sys.exit(1)
        return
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
    def startup():
        if len(sys.argv)>1:
            window.open_database(Path(sys.argv[1]))
        elif saved and Path(saved).is_file() and window.settings.value("installation") == str(app_folder().resolve()):
            window.open_database(Path(saved))
        else:
            window.open_database(initialize())
    window.guard(startup)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
