"""Паспорт участка и повторный отбор."""
from contextlib import closing
from sqlite3 import Error

from PySide6.QtCore import QDate, QSignalBlocker
from PySide6.QtWidgets import (QComboBox, QDateEdit, QDialog, QDoubleSpinBox, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout)

from . import soil_sites as sites
from .sfedu_dialog import grid, item, selected
from .workspace_pair import connect


class Sites(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.path = window.path
        self.setWindowTitle("Паспорта участков")
        self.resize(990, 520)
        layout = QVBoxLayout(self)
        self.site, self.point = QComboBox(), QComboBox()
        for combo, title, action in ((self.site, "Участок", self.new_site),
                                     (self.point, "Точка", self.new_point)):
            row = QHBoxLayout()
            layout.addLayout(row)
            combo.setAccessibleName(title)
            row.addWidget(QLabel(title))
            row.addWidget(combo, 1)
            button = QPushButton("Добавить…")
            button.setAccessibleName("Добавить участок" if combo is self.site else "Добавить точку")
            button.clicked.connect(action)
            row.addWidget(button)
            if combo is self.point:
                self.add_point = button
        self.table = grid("История проб по слоям", ("Дата", "Проба", "От, см", "До, см",
                                                     "Методика", "Исполнитель", "Исходная проба"))
        self.table.setSortingEnabled(False)
        layout.addWidget(self.table)
        self.status = QLabel()
        layout.addWidget(self.status)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.add = QPushButton("Новая проба…")
        self.repeat = QPushButton("Повторить отбор по выбранной пробе…")
        self.add.clicked.connect(lambda: self.sample(False))
        self.repeat.clicked.connect(lambda: self.sample(True))
        for button in (self.add, self.repeat):
            row.addWidget(button)
        self.table.itemSelectionChanged.connect(
            lambda: self.repeat.setEnabled(bool(self.table.selectedItems())))
        self.site.currentIndexChanged.connect(lambda: window.guard(self.points))
        self.point.currentIndexChanged.connect(lambda: window.guard(self.refresh))
        self.reload()

    def reload(self, current=None):
        with closing(connect(self.path, readonly=True)) as db, QSignalBlocker(self.site):
            self.site.clear()
            for uid, name, soil, purpose in db.execute("SELECT * FROM soil_site ORDER BY name,id"):
                self.site.addItem(f"{name} · {soil} · {purpose} · {uid[-8:]}", uid)
            if current:
                self.site.setCurrentIndex(self.site.findData(current))
        self.points()

    def points(self, current=None):
        site = self.site.currentData()
        self.add_point.setEnabled(bool(site))
        with closing(connect(self.path, readonly=True)) as db, QSignalBlocker(self.point):
            self.point.clear()
            for code, location in db.execute("SELECT code,location FROM soil_point WHERE site=? ORDER BY code", (site,)):
                self.point.addItem(f"{code} · {location}", code)
            if current:
                self.point.setCurrentIndex(self.point.findData(current))
        self.refresh()

    def refresh(self):
        self.table.clear()
        self.repeat.setEnabled(False)
        site, point = self.site.currentData(), self.point.currentData()
        self.add.setEnabled(bool(point))
        for row in sites.history(self.path, site, point):
            item(self.table, (QDate.fromString(row[0], "yyyy-MM-dd").toString("dd.MM.yyyy"), *row[1:]), row)
        self.status.setText("Добавьте участок." if not site else "Добавьте точку отбора." if not point
                            else "Пробы сгруппированы по слоям. Для повторного отбора выберите исходную строку.")

    def form(self, title, fields, save):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        layout = QFormLayout(dialog)
        for label, field in fields:
            layout.addRow(label, field)
        submit = QPushButton("Сохранить")
        layout.addRow(submit)

        def accept():
            try:
                save()
            except (ValueError, Error) as exc:
                QMessageBox.warning(dialog, title, str(exc))
                return
            dialog.accept()

        submit.clicked.connect(accept)
        dialog.exec()

    def new_site(self):
        name, soil, purpose = QLineEdit(), QLineEdit(), QLineEdit()
        self.form("Новый участок", [("Название", name), ("Тип почвы", soil), ("Назначение", purpose)],
                  lambda: self.reload(sites.create_site(self.path, name.text(), soil.text(), purpose.text())))

    def new_point(self):
        code, location = QLineEdit(), QLineEdit()
        self.form("Точка отбора", [("Шифр точки", code), ("Ориентир или координаты", location)],
                  lambda: self.points(sites.add_point(self.path, self.site.currentData(), code.text(), location.text())))

    def sample(self, repeat):
        origin = selected(self.table) if repeat else None
        code, method, collector = QLineEdit(), QLineEdit(), QLineEdit()
        day = QDateEdit(QDate.currentDate())
        day.setDisplayFormat("dd.MM.yyyy")
        day.setMaximumDate(QDate.currentDate())
        day.setCalendarPopup(True)
        top, bottom = QDoubleSpinBox(), QDoubleSpinBox()
        for index, field in enumerate((top, bottom), 2):
            field.setRange(0, 100000)
            if origin:
                field.setValue(origin[index])
                field.setReadOnly(True)
        if origin:
            method.setText(origin[4])

        def save():
            sites.add_sample(self.path, self.site.currentData(), self.point.currentData(), code.text(),
                             day.date().toString("yyyy-MM-dd"), method.text(), collector.text(),
                             top.value(), bottom.value(), repeat=origin[1] if origin else None)
            self.refresh()

        self.form(f"Повторный отбор по пробе {origin[1]}" if origin else "Новая проба",
                  [("Шифр пробы", code), ("Дата", day), ("Верх слоя, см", top), ("Низ слоя, см", bottom),
                   ("Методика отбора", method), ("Исполнитель", collector)], save)
