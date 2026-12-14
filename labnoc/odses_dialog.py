"""Поиск по условиям и выпуск книги из выбранной строки истории."""
from pathlib import Path
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QLineEdit, QPlainTextEdit, QSpinBox)
from . import odses_exchange as exchange, odses_profiles


def form(window, title, labels, initial, action):
    dialog = QDialog(window)
    dialog.setWindowTitle(title)
    dialog.resize(740, 450)
    from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget
    outer = QVBoxLayout(dialog)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    content = QWidget()
    scroll.setWidget(content)
    outer.addWidget(scroll)
    layout = QFormLayout(content)
    fields = {}
    for key, label in labels.items():
        if key in ("axes", "environment", "questions", "variants"):
            widget = QPlainTextEdit(initial.get(key, ""))
            widget.setFixedHeight(62)
        else:
            widget = QLineEdit(initial.get(key, ""))
        fields[key] = widget
        layout.addRow(label, widget)
    if initial:
        for key, label in (("plots", "Делянок на вариант"), ("parallels", "Параллелей на пробу")):
            widget = QSpinBox()
            widget.setRange(1, 100)
            widget.setValue(initial.get(key, 1))
            layout.addRow(label, widget)
            fields[key] = widget
    else:
        control = QComboBox()
        control.addItems(["Любой вариант", "Контроль", "Опытный вариант"])
        layout.addRow("Контроль", control)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    buttons.button(QDialogButtonBox.Ok).setText(action)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    outer.addWidget(buttons)
    if dialog.exec() != QDialog.Accepted:
        return None
    result = {}
    for key, widget in fields.items():
        if isinstance(widget, QPlainTextEdit):
            result[key] = widget.toPlainText()
        elif isinstance(widget, QSpinBox):
            result[key] = widget.value()
        else:
            result[key] = widget.text()
    if not initial:
        result["control"] = (None, 1, 0)[control.currentIndex()]
    return result


def search(window):
    window.require_db()
    fields = form(window, "Поиск ССР по условиям",
                  dict(indicator="Показатель", axes="Оси или уровни по строкам",
                       environment="Условия по строкам"), {}, "Найти")
    if fields:
        indicator = fields.pop("indicator")
        reference = odses_profiles.custom_profile(**fields)
        window.show_search(*odses_profiles.search(window.path, reference, indicator))


def issue(window):
    index = window.table.currentRow()
    if index < 0:
        raise ValueError("Выберите строку поиска")
    row = window.visible[index]
    initial = exchange.draft(window.path, row)
    while True:
        fields = form(window, "Задание ODSES 4.1", exchange.FIELDS, initial, "Выпустить XLSX")
        if not fields:
            return
        folder = QFileDialog.getExistingDirectory(window, "Папка для задания")
        if not folder:
            return
        try:
            path = exchange.issue(window.path, row[-1], fields, Path(folder))
        except ValueError as exc:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.warning(window, "Проверка задания", str(exc))
            initial = fields
            continue
        window.status.setText(f"Задание сохранено · {path}")
        return
