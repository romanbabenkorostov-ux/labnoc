"""Прогноз на срок и проверка по повторному отбору."""
from sqlite3 import Error

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (QDateEdit, QDialog, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QMessageBox, QPushButton, QVBoxLayout)

from . import soil_forecast as model
from .sfedu_dialog import grid, item, selected


def calendar(day):
    field = QDateEdit(day)
    field.setDisplayFormat("dd.MM.yyyy")
    field.setCalendarPopup(True)
    return field


class Forecast(QDialog):
    def __init__(self, parent, site, sample, fields):
        super().__init__(parent)
        self.args = (parent.path, site, sample, fields)
        self.setWindowTitle("Прогноз · " + " · ".join(fields[1:]))
        self.resize(960, 470)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Ряд заканчивается выбранной пробой. Для проверки выберите последнюю пробу, "
                                "включая проверочный отбор."))
        self.table = grid("Ряд наблюдений", ("Проба", "Отбор", "Получено", "Значение", "Методика отбора",
                                              "Источник", "В расчёте"))
        layout.addWidget(self.table)
        line = QHBoxLayout()
        layout.addLayout(line)
        self.received = calendar(QDate.currentDate())
        self.received.setMaximumDate(QDate.currentDate())
        self.received.setAccessibleName("Дата получения результата")
        line.addWidget(self.received)
        button = QPushButton("Подтвердить дату получения выбранного результата")
        button.clicked.connect(self.confirm)
        line.addWidget(button)
        form = QFormLayout()
        layout.addLayout(form)
        self.cutoff = calendar(QDate.currentDate())
        self.cutoff.setMaximumDate(QDate.currentDate())
        self.target = calendar(QDate.currentDate().addDays(1))
        form.addRow("Сведения на дату", self.cutoff)
        form.addRow("Прогноз на дату", self.target)
        self.goal = QLineEdit()
        self.goal.setPlaceholderText("Необязательно, в единицах измерения пробы")
        form.addRow("Целевая концентрация, " + fields[3], self.goal)
        self.goal.editingFinished.connect(self.render)
        self.result = QLabel()
        self.result.setTextFormat(Qt.PlainText)
        self.result.setWordWrap(True)
        self.result.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.result)
        layout.addWidget(QLabel("Линейное продолжение наблюдаемой тенденции. Изменения обработки и сезонность не учтены."))
        self.cutoff.dateChanged.connect(self.render)
        self.target.dateChanged.connect(self.render)
        self.reload()

    def reload(self):
        self.history = model.series(*self.args)
        self.render()

    def confirm(self):
        try:
            row = selected(self.table)
            if row.value is None or row.available:
                raise ValueError("Выберите измерение без даты получения.")
            day = self.received.date().toPython()
            if QMessageBox.question(self, "Подтверждение даты",
                                    f"Проба {row.code}. Результат получен {day:%d.%m.%Y}? "
                                    "Запись даты однократная.", QMessageBox.Yes | QMessageBox.No,
                                    QMessageBox.No) != QMessageBox.Yes:
                return
            path, site, _, fields = self.args
            model.confirm(path, site, row.code, fields, day)
            self.reload()
        except (Error, ValueError) as exc:
            QMessageBox.warning(self, "Дата получения", str(exc))

    def render(self):
        cutoff = self.cutoff.date().toPython()
        target = self.target.date().toPython()
        self.table.clear()
        for row in self.history:
            status = ("Нет измерения" if row.value is None else "Нет даты" if not row.available else
                      "Проверка" if row.sampled == target else "Позже даты" if row.available > cutoff else "Доступно")
            item(self.table, (row.code, row.sampled.strftime("%d.%m.%Y"),
                              row.available.strftime("%d.%m.%Y") if row.available else None,
                              row.value, row.method, row.source, status), row)
        try:
            known, prediction, actual, errors = model.calculate(self.history, cutoff, target)
        except ValueError as exc:
            self.result.setText(str(exc))
            return
        unit = self.args[3][3]
        text = (f"Отборов в расчёте {len(known)}. Прогноз {prediction:.8g} {unit}. "
                f"Последнее значение {known[-1].value:.8g} {unit}.")
        if errors is None:
            text += " Нет сопоставимого измерения с подтверждённой датой на этот срок."
        else:
            text += (f" Факт {actual.value:.8g} {unit}. Абсолютная ошибка прогноза {errors[0]:.8g} {unit}, "
                     f"ошибка сохранения последнего значения {errors[1]:.8g} {unit}.")
        limits = model.sensitivity(known, cutoff, target)
        if len(limits) >= 2:
            text += (f"\nПри исключении одного отбора — {min(limits):.6g}…{max(limits):.6g} {unit} "
                     f"({len(limits)} из {len(known)} расчётов). Это не доверительный интервал.")
        else:
            text += "\nДля оценки чувствительности нужны от четырёх дат и два допустимых пересчёта."
        if self.goal.text().strip():
            try:
                goal = float(self.goal.text().strip().replace(",", "."))
                text += "\n" + model.goal_date(known, cutoff, target, goal)
            except ValueError:
                text += "\nУкажите конечную неотрицательную цель."
        path, site, _, fields = self.args
        try:
            comparison = model.paired(path, site, known, fields, cutoff, target)
        except (Error, ValueError) as exc:
            comparison = f"Парный прогноз недоступен. {exc}"
        self.result.setText(text + ("\n" + comparison if comparison else ""))
