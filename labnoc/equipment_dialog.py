"""Подбор оборудования для выбранной редакции опыта."""
from contextlib import closing
from pathlib import Path

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QCheckBox, QDateEdit, QDialog, QDialogButtonBox,
                               QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from . import equipment, workspace_pair as pair


def selected(window):
    index = window.table.currentRow()
    if index < 0:
        raise ValueError("Выберите опыт или набор.")
    row = window.visible[index]
    if window.section.currentText() == "Опыты":
        return window.identities[row[2]], row[3], row[0]
    if window.section.currentText() == equipment.HISTORY:
        return row[14], row[15], row[0]
    return row[4], row[5], row[1]


def add_unit(window):
    dialog = QDialog(window)
    dialog.setWindowTitle("Новый прибор")
    form = QFormLayout(dialog)
    fields = []
    for label in ("Инвентарный номер", "Название", "Организация по источнику"):
        field = QLineEdit()
        fields.append(field)
        form.addRow(label, field)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    if dialog.exec() == QDialog.Accepted:
        uid = equipment.add_unit(window.path, *(f.text() for f in fields))
        window.refresh()
        window.query.setText(uid)


class EquipmentDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.path = window.path
        self.uid, self.revision, title = selected(window)
        self.setWindowTitle("Оборудование опыта")
        self.resize(1150, 715)
        outer = QVBoxLayout(self)
        heading = QLabel(title)
        heading.setTextFormat(Qt.PlainText)
        heading.setWordWrap(True)
        outer.addWidget(heading)
        self.common = QDateEdit()
        self.common.setCalendarPopup(True)
        self.common.setDisplayFormat("dd.MM.yyyy")
        self.common.setDate(QDate.currentDate())
        dates = QFormLayout()
        dates.addRow("Дата использования для набора", self.common)
        outer.addLayout(dates)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по названию, инвентарному номеру, организации или UUID")
        outer.addWidget(self.search)
        self.units = QTableWidget(0, 5)
        self.units.setHorizontalHeaderLabels(equipment.UNIT_HEADERS[:5])
        self.units.setSelectionBehavior(QTableWidget.SelectRows)
        self.units.setSelectionMode(QTableWidget.ExtendedSelection)
        self.units.setEditTriggers(QTableWidget.NoEditTriggers)
        self.units.setColumnWidth(1, 420)
        self.units.setColumnWidth(2, 220)
        self.units.setColumnWidth(4, 275)
        outer.addWidget(self.units)
        controls = QHBoxLayout()
        outer.addLayout(controls)
        for text, action in (("Добавить выбранные ↓", self.add), ("Убрать из набора", self.remove)):
            button = QPushButton(text)
            button.clicked.connect(action)
            controls.addWidget(button)
        outer.addWidget(QLabel("Двойной щелчок для правки. Даты в формате ГГГГ-ММ-ДД. Пустое начало означает общую дату, пустой конец — один день."))
        self.table = QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels(equipment.HEADERS[2:12])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        for i, width in enumerate((140, 250, 190, 110, 110, 180, 160, 150, 150, 150)):
            self.table.setColumnWidth(i, width)
        outer.addWidget(self.table)
        self.basis = QLineEdit()
        self.basis.setPlaceholderText("Общее основание подтверждения для строк с пустым полем «Основание»")
        outer.addWidget(self.basis)
        self.confirm = QCheckBox("Подтверждаю организации и даты использования для всех строк набора")
        outer.addWidget(self.confirm)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        outer.addWidget(buttons)
        with closing(pair.connect(self.path, True)) as db:
            self.registry = db.execute(equipment.UNITS).fetchall()
            self.previous = equipment.latest(db, self.uid, self.revision)
            for row in equipment.contents(db, self.previous):
                self.common.setDate(QDate.fromString(row[1], "yyyy-MM-dd"))
                values = list(row[2:12])
                if row[5] == row[1]:
                    values[3] = ""
                if row[6] == row[5]:
                    values[4] = ""
                self.append(row[12], values)
        self.search.textChanged.connect(self.filter)
        self.units.verticalHeader().setDefaultSectionSize(24)
        self.filter("")
        self.table.itemChanged.connect(self.reset_confirmation)
        self.common.dateChanged.connect(self.reset_confirmation)
        self.basis.textEdited.connect(self.reset_confirmation)

    def reset_confirmation(self):
        self.confirm.setChecked(False)

    def filter(self, text):
        terms = text.casefold().split()
        self.units.clearSelection()
        rows = [r for r in self.registry if all(t in " ".join(r[:3] + (r[4],)).casefold() for t in terms)]
        self.units.setRowCount(len(rows))
        for n, row in enumerate(rows):
            for col, value in enumerate(row[:5]):
                self.units.setItem(n, col, QTableWidgetItem(value or ""))

    def append(self, uid, values):
        n = self.table.rowCount()
        self.table.insertRow(n)
        for col, value in enumerate(values):
            item = QTableWidgetItem(value or "")
            if col < 2:
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            if col == 0:
                item.setData(Qt.UserRole, uid)
            self.table.setItem(n, col, item)

    def add(self):
        present = {self.table.item(n, 0).data(Qt.UserRole) for n in range(self.table.rowCount())}
        for index in self.units.selectionModel().selectedRows():
            n = index.row()
            uid = self.units.item(n, 4).text()
            if uid not in present:
                self.append(uid, [self.units.item(n, i).text() for i in range(3)] + [""] * 7)

    def remove(self):
        for n in sorted((i.row() for i in self.table.selectionModel().selectedRows()), reverse=True):
            self.table.removeRow(n)
        self.reset_confirmation()

    def save(self):
        if not self.confirm.isChecked():
            QMessageBox.warning(self, self.windowTitle(), "Проверьте и подтвердите организации и даты.")
            return
        items = []
        for n in range(self.table.rowCount()):
            fields = [self.table.item(n, i).text().strip() for i in range(2, 10)]
            fields[3] = fields[3] or self.basis.text()
            items.append((self.table.item(n, 0).data(Qt.UserRole), *fields))
        try:
            self.sid = equipment.save(self.path, self.uid, self.revision,
                                      self.common.date().toString("yyyy-MM-dd"), items, self.previous)
        except ValueError as exc:
            QMessageBox.warning(self, self.windowTitle(), str(exc))
            return
        self.accept()


def edit(window):
    window.require_db()
    if window.section.currentText() == equipment.REGISTRY:
        add_unit(window)
        return
    dialog = EquipmentDialog(window)
    if dialog.exec() == QDialog.Accepted:
        window.section.setCurrentText(equipment.HISTORY)
        window.refresh()
        window.query.setText(dialog.sid)


def export(window, folder):
    uid, revision, _ = selected(window)
    with closing(pair.connect(window.path, True)) as db:
        sid = (window.visible[window.table.currentRow()][16] if window.section.currentText() == equipment.HISTORY
               else equipment.latest(db, uid, revision))
        if not sid:
            return None
        data = equipment.html(db, sid)
    path = Path(folder) / (sid + ".html")
    if path.exists():
        if path.read_bytes() != data:
            raise FileExistsError(f"Файл уже существует — {path}")
    else:
        with path.open("xb") as stream:
            stream.write(data)
    return path
