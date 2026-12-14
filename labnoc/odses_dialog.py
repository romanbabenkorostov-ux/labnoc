"""Поиск по условиям и выпуск книги из выбранной строки истории."""
from contextlib import closing
from pathlib import Path
from . import workspace_pair as pair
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
        sets = QComboBox()
        sets.addItem("Без набора оборудования", None)
        with closing(pair.connect(window.path, True)) as db:
            for uid, title, used, recorded in db.execute(
                    "SELECT id,title,used_on,recorded FROM equipment_set ORDER BY recorded DESC"):
                sets.addItem(f"{used} · {title[:65]} · {recorded[:19]} · {uid}", uid)
        sets.setCurrentIndex(max(0, sets.findData(initial.get("equipment_set"))))
        layout.addRow("Оборудование опыта", sets)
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
    if initial:
        result["equipment_set"] = sets.currentData()
    else:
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


def selected_id(window):
    window.require_db()
    selected = window.table.selectionModel().selectedRows()
    ids = {window.visible[index.row()][-1] for index in selected}
    if len(ids) != 1:
        raise ValueError("Выберите строки одной квитанции или одного задания.")
    return ids.pop()


def export_receipt(window):
    from . import odses_receipt
    digest = selected_id(window)
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("Неверный номер квитанции")
    name, _ = QFileDialog.getSaveFileName(window, "Вся квитанция для внутреннего обмена",
                                          digest + ".jsonld", "JSON-LD (*.jsonld)",
                                          options=QFileDialog.Option.DontConfirmOverwrite)
    if name:
        target = Path(name)
        if target.suffix.lower() != ".jsonld":
            target = Path(name + ".jsonld")
        odses_receipt.save(window.path, digest, target)
        window.status.setText(f"Выгружена вся квитанция · {target}")


def export_plan(window):
    from uuid import UUID
    uid = str(UUID(selected_id(window)))
    folder = QFileDialog.getExistingDirectory(window, "Папка для плана с исходным заданием XLSX")
    if folder:
        path = Path(folder) / (uid + ".html")
        content = exchange.order_card(window.path, uid)
        try:
            with path.open("xb") as stream:
                stream.write(content)
        except FileExistsError as exc:
            raise ValueError("План уже существует. Выберите другую папку.") from exc
        window.status.setText(f"План опыта с заданием XLSX · {path}")


def trace(window):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel, QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QPushButton
    from . import odses_trace, pilot_records

    window.require_db()
    selected = window.table.selectionModel().selectedRows()
    if len(selected) != 1:
        raise ValueError("Выберите одну строку.")
    row = window.visible[selected[0].row()]
    section = window.section.currentText()
    if section == odses_profiles.SECTION:
        heading, explanation, pages = odses_profiles.details(window.path, row[-1], row[-2])
    else:
        code, note, pages = odses_trace.read(window.path, section, row)
        heading = f"Связи и источники · {code}"
        explanation = (f"Опыт {code} · {note or 'Примечание об источнике отсутствует'}\n"
                       "Показаны прямые связи из пакета. Пустая вкладка означает, что ссылки не указаны.")
    dialog = QDialog(window)
    dialog.setWindowTitle(heading)
    dialog.resize(1140, 620)
    layout = QVBoxLayout(dialog)
    label = QLabel()
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    label.setText(explanation)
    layout.addWidget(label)
    tabs = QTabWidget()
    layout.addWidget(tabs)
    for title, (headers, rows) in pages.items():
        table = QTableWidget(len(rows), len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        for i, values in enumerate(rows):
            for j, value in enumerate(values):
                table.setItem(i, j, QTableWidgetItem("" if value is None else str(value)))
        table.horizontalHeader().setMaximumSectionSize(340)
        table.resizeColumnsToContents()
        table.resizeRowsToContents()
        tabs.addTab(table, f"{title} · {len(rows)}")
    for index in range(tabs.count()):
        if tabs.widget(index).rowCount():
            tabs.setCurrentIndex(index)
            break
    save = QPushButton("Сохранить вкладку XLSX…")
    layout.addWidget(save)

    def save_page():
        title = list(pages)[tabs.currentIndex()]
        name, _ = QFileDialog.getSaveFileName(dialog, "Сохранить вкладку", title + ".xlsx", "Excel (*.xlsx)")
        if name:
            path = Path(name)
            if path.suffix.lower() != ".xlsx":
                raise ValueError("Выберите файл .xlsx")
            pilot_records.save_book(path, *pages[title])

    save.clicked.connect(lambda: window.guard(save_page))
    tabs.currentChanged.connect(lambda _: save.setEnabled(bool(tabs.currentWidget().rowCount())))
    save.setEnabled(bool(tabs.currentWidget().rowCount()))
    dialog.exec()


def review(window):
    from . import odses_review as reviews
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel
    index = window.table.currentRow()
    if index < 0:
        raise ValueError("Выберите строку возврата.")
    reviews.require_expert()
    row = dict(zip(window.headers, window.visible[index]))
    dialog = QDialog(window)
    dialog.setWindowTitle("Решение эксперта")
    dialog.resize(610, 340)
    layout = QFormLayout(dialog)
    for field in ("Показатель", "Вариант", "Проба", "Параллель", "Значение", "Единица", "Адрес", "Статус значения", "Итог проверки", "Версия"):
        value = row[field]
        if field == "Статус значения":
            value = reviews.STATUSES.get(value, "Не назначен")
        if field == "Итог проверки":
            value = reviews.OUTCOMES.get(value, "Не проверено")
        label = QLabel("Пропуск" if value is None else str(value))
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        layout.addRow(field, label)
    status = QComboBox()
    for code, text in reviews.STATUSES.items():
        if row["Значение"] is not None or code == "not_measured":
            status.addItem(text, code)
    status.setCurrentIndex(-1)
    layout.addRow("Новый статус значения", status)
    outcome = QComboBox()
    for code, text in reviews.OUTCOMES.items():
        outcome.addItem(text, code)
    outcome.setCurrentIndex(-1)
    layout.addRow("Новый итог проверки", outcome)
    reason = QPlainTextEdit()
    layout.addRow("Основание", reason)
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    save = buttons.button(QDialogButtonBox.Ok)
    save.setText("Записать решение")
    save.setEnabled(False)

    def validate():
        save.setEnabled(bool(status.currentData() and outcome.currentData() and reason.toPlainText().strip()))

    status.currentIndexChanged.connect(validate)
    outcome.currentIndexChanged.connect(validate)
    reason.textChanged.connect(validate)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addRow(buttons)
    if dialog.exec() == QDialog.Accepted:
        reviews.decide(window.path, row["Квитанция"], row["Ключ строки"], row["Версия"],
                       status.currentData(), outcome.currentData(), reason.toPlainText())
        window.refresh()
        window.status.setText("Решение записано. История доступна в разделе «ODSES · Решения экспертов».")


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
        window.query.clear()
        window.section.setCurrentText(exchange.ORDERS)
        window.query.setText(path.stem)
        window.table.selectRow(0)
        window.status.setText(f"Задание сохранено · {path}. Для плана с книгой нажмите «Экспорт HTML».")
        return
