"""Выбор наблюдений и просмотр возвратов серии."""
from contextlib import closing
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton, QTabWidget,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import odses_dialog, odses_exchange as exchange, odses_matrix as matrix, odses_team as team
from . import workspace_pair as pair


def show(window, initial=None):
    dialog = QDialog(window)
    dialog.resize(970, 660)
    tabs = QTabWidget()
    QVBoxLayout(dialog).addWidget(tabs)
    with closing(pair.connect(window.path, True)) as db:
        if initial is None:
            uid = odses_dialog.selected_id(window)
            initial = team.order(db, uid)
            if "assignment" in initial:
                uid = initial["assignment"]["root"]
                initial = team.order(db, uid)
            series = initial.get("matrix", {}).get("series", uid)
            headers = ("Срок по плану", "Показатель", "Методика", "Вариант", "Делянка", "Проба",
                       "Параллель", "Результат", "Книга · ячейка · квитанция", "Задание", "Срок по факту")
            grid = QTableWidget(0, len(headers))
            grid.setHorizontalHeaderLabels(headers)
            grid.setEditTriggers(QTableWidget.NoEditTriggers)
            for i, row in enumerate(matrix.overview(db, series)):
                grid.insertRow(i)
                for j, value in enumerate(row):
                    grid.setItem(i, j, QTableWidgetItem(str(value)))
            grid.resizeColumnsToContents()
            grid.horizontalHeader().moveSection(10, 1)
            grid.resizeRowsToContents()
            grid.setSortingEnabled(True)
            tabs.addTab(grid, "Результаты серии")
        else:
            series = pair.uuid7()
        templates = db.execute("""SELECT DISTINCT json_extract(plan,'$.matrix.template')
            FROM odses_order WHERE json_type(plan,'$.matrix') IS NOT NULL""").fetchall()

    dialog.setWindowTitle("Матрица опыта · " + initial["project"])
    page = QWidget()
    tabs.addTab(page, "Добавить задание")
    form = QFormLayout(page)
    fields = {}
    for key in ("indicator", "unit", "method", "executor"):
        fields[key] = QLineEdit(initial[key])
        fields[key].setAccessibleName(exchange.FIELDS[key])
        form.addRow(exchange.FIELDS[key], fields[key])
    methods = odses_dialog.method_picker(window, fields)
    if methods:
        form.insertRow(0, "Заполнить по методике", methods)
    term = QLineEdit()
    term.setAccessibleName("Срок наблюдения")
    term.setPlaceholderText("Например, 7-е сутки после внесения")
    form.addRow("Срок наблюдения", term)
    template = QComboBox()
    template.setAccessibleName("Шаблон описания")
    template.setEditable(True)
    template.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    template.addItems(list(dict.fromkeys([matrix.DEFAULT] + [t for t, in templates])))
    template.setCurrentText(initial.get("matrix", {}).get("template", matrix.DEFAULT))
    form.addRow("Шаблон описания", template)
    sets = odses_dialog.equipment_picker(window)
    if initial.get("equipment"):
        sets.insertItem(0, "Оставить оборудование исходного задания", "original")
        sets.setCurrentIndex(0)
        fields["method"].textChanged.connect(lambda: sets.setCurrentIndex(1))
    form.addRow("Оборудование опыта", sets)
    choices = QListWidget()
    choices.setAccessibleName("Пробы и параллели")
    for slot in exchange.slots(initial):
        variant, plot, sample, parallel = slot
        item = QListWidgetItem(f"{variant} · делянка {plot} · проба {sample} · параллель {parallel}", choices)
        item.setData(Qt.UserRole, slot)
        item.setCheckState(Qt.Unchecked)
    form.addRow("Отметьте пробы", choices)
    issue = QPushButton("Выпустить XLSX для отмеченных проб")
    form.addRow(issue)
    output = None

    def save():
        nonlocal output
        try:
            values = matrix.base(initial)
            values.update({k: w.text() for k, w in fields.items()})
            when = term.text().strip()
            values["environment"] += "\n" + matrix.TERM + when
            if sets.currentData() != "original":
                values["equipment_set"] = sets.currentData()
            plan = exchange.prepare(window.path, initial["search_id"], values)
            if sets.currentData() == "original":
                plan["equipment"] = initial["equipment"]
            plan["matrix"] = dict(series=series, term=when, template=template.currentText())
            plan["selection"] = [choices.item(i).data(Qt.UserRole) for i in range(choices.count())
                                 if choices.item(i).checkState() == Qt.Checked]
            matrix.validate(plan)
            from . import project_files as files
            folder = QFileDialog.getExistingDirectory(dialog, "Папка для задания", str(files.order(window.path, plan) / files.STEPS[2]))
            if folder:
                output = exchange.issue_plan(window.path, plan, Path(folder))
                files.collect_after_issue(window, output)
                dialog.accept()
        except (ValueError, OSError) as exc:
            QMessageBox.warning(dialog, "Проверка задания", str(exc))

    issue.clicked.connect(save)
    if dialog.exec() == QDialog.Accepted and output:
        window.browse(exchange.ORDERS)
        window.query.setText(output.stem)
        window.table.selectRow(0)
        window.status.setText(f"Задание сохранено · {output}")
        return output
