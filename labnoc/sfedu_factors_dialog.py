"""Сопоставление вариантов и диагностика состава сохранённой выборки."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout,
                               QPushButton, QTabWidget, QVBoxLayout, QWidget)

from . import sfedu_analysis as model, sfedu_factors as factors
from .sfedu_analysis_dialog import label
from .sfedu_dialog import navigation, grid, item

CASES = ("Шифр", "Год", "Вариант", "Y", "X1", "X2", "Адрес Y", "Адрес X1", "Адрес X2")
PREDICTIONS = ("Шифр", "Год", "Исключённый вариант", "Факт", "Прогноз", "Среднее обучения",
               "|Ошибка модели|", "|Ошибка среднего|")


def fill(table, rows):
    table.clear()
    for row in rows:
        entry = item(table, [f"{v:.7g}" if isinstance(v, float) else v for v in row])
        for i, value in enumerate(row):
            if value is not None:
                entry.setToolTip(i, str(value))


class FactorsDialog(QDialog):
    def __init__(self, parent, node):
        super().__init__(parent)
        self.analysis = parent
        self.node = node
        self.records = model.snapshot(node)
        self.groups = factors.series(self.records)
        self.changed = sum(parent.records.get(k) != row for k, row in self.records.items())
        self.setWindowTitle("Факторы и достаточность · " + node.title)
        self.resize(1170, 735)
        layout = QVBoxLayout(self)
        navigation(self, layout, "Факторы и достаточность")
        self.response = QComboBox()
        self.response.setAccessibleName("Отклик Y")
        layout.addWidget(self.response)
        bar = QHBoxLayout()
        self.axes = []
        for i in factors.AXES:
            box = QComboBox()
            box.setAccessibleName(model.COLUMNS[i])
            box.currentIndexChanged.connect(self.calculate)
            self.axes.append(box)
            bar.addWidget(label("База · " + model.COLUMNS[i]))
            bar.addWidget(box, 1)
        layout.addLayout(bar)
        self.summary = label()
        layout.addWidget(self.summary)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.checks = grid("Достаточность", ["Проверка", "Наблюдения и необходимые действия"])
        self.checks.setColumnWidth(0, 210)
        self.checks.setUniformRowHeights(False)
        self.checks.setWordWrap(True)
        self.tabs.addTab(self.checks, "Достаточность")
        self.cells = grid("Факторные сочетания", factors.HEADERS)
        self.tabs.addTab(self.cells, "Сочетания и взаимодействия")
        self.cells.itemDoubleClicked.connect(self.trace)
        self.coverage = grid("Сопоставимость", factors.COVERAGE)
        self.tabs.addTab(self.coverage, "Совместные измерения")
        regression = QWidget()
        panel = QVBoxLayout(regression)
        form = QFormLayout()
        panel.addLayout(form)
        self.predictors = [QComboBox(), QComboBox()]
        for n, box in enumerate(self.predictors, 1):
            box.addItem("Выберите количественный фактор")
            form.addRow(f"X{n}", box)
        for key in sorted(self.groups):
            book, sheet, indicator, unit = key
            for box in (self.response, *self.predictors):
                box.addItem(f"{indicator} · {unit} · {sheet} · {book}", key)
        for box in self.predictors:
            box.currentIndexChanged.connect(self.fit)
        self.coefficients = grid("Модель", ["Y = b₀ + b₁X1 + b₂X2", "Результат"])
        self.coefficients.setColumnWidth(0, 365)
        self.coefficients.setUniformRowHeights(False)
        self.coefficients.setWordWrap(True)
        panel.addWidget(self.coefficients)
        self.cases = grid("Полные записи", CASES)
        panel.addWidget(self.cases)
        self.tabs.addTab(regression, "Два количественных фактора")
        validation = QWidget()
        panel = QVBoxLayout(validation)
        self.nonnegative = QCheckBox("Отрицательные значения отклика физически невозможны")
        panel.addWidget(self.nonnegative)
        self.verdict = label()
        panel.addWidget(self.verdict)
        self.predictions = grid("Прогнозы по исключённым вариантам", PREDICTIONS)
        panel.addWidget(self.predictions)
        self.tabs.addTab(validation, "Проверка модели")
        self.nonnegative.toggled.connect(self.fit)
        self.hint = label()
        layout.addWidget(self.hint)
        self.tabs.currentChanged.connect(self.explain)
        self.explain()
        save = QPushButton("Сохранить расчёт и выборку в XLSX…")
        save.clicked.connect(lambda: parent.archive.window.guard(self.export))
        layout.addWidget(save)
        self.response.currentIndexChanged.connect(self.reset)
        self.reset()

    def explain(self):
        self.hint.setText((
            "Проверка структуры, а не статистической мощности. Разные шифры не гарантируют независимость.",
            "Δ = среднее минус база в том же году и материале. Взаимодействия — разности разностей. "
            "Прочерк означает, что сравнение не определено. Двойной щелчок откроет первую ячейку группы.",
            "Совпадение требует общего шифра сосуда или делянки, года и варианта. "
            "Повторяющиеся ключи исключаются. Это попарная проверка, а не число полных троек.",
            "Только однозначные числовые записи с шифром сосуда или делянки, годом и вариантом. "
            "Формулы и сводки NPK исключены. Сравнение описательное, независимость проверяет автор.",
            "Укажите X1 и X2 на предыдущей вкладке. Каждый вариант целиком исключается из обучения. "
            "MAE — средняя абсолютная ошибка, RMSE — корень из средней квадратичной ошибки. "
            "Для переноса на новый участок нужна независимая проверка."
        )[self.tabs.currentIndex()])

    def reset(self):
        self.nonnegative.blockSignals(True)
        self.nonnegative.setChecked(self.response.currentData()[2] in ("ДДТ", "Урожайность", "Азот"))
        self.nonnegative.blockSignals(False)
        for box, choices in zip(self.axes, factors.levels(self.groups[self.response.currentData()])):
            box.blockSignals(True)
            box.clear()
            for value in choices:
                box.addItem(str(value or "Без указания"), value)
            box.blockSignals(False)
        self.calculate()

    def calculate(self):
        self.report = factors.analyze(self.records, self.response.currentData(),
                                      tuple(b.currentData() for b in self.axes), self.changed)
        fill(self.checks, self.report.checks)
        fill(self.cells, self.report.groups)
        fill(self.coverage, self.report.coverage)
        self.summary.setText(self.report.checks[0][1] + " " + model.summary(self.groups[self.response.currentData()]))
        self.fit()

    def fit(self):
        self.predictor_keys = [b.currentData() for b in self.predictors if b.currentData()]
        self.notes, self.complete, self.forecasts = factors.evaluate(
            self.groups, self.response.currentData(), self.predictor_keys,
            nonnegative=self.nonnegative.isChecked())
        metrics = dict(self.notes)
        if self.forecasts:
            self.verdict.setText(f"{metrics['Решение']} · MAE модели {metrics['MAE модели']:.5g}, "
                                 f"среднего {metrics['MAE среднего']:.5g} · "
                                 f"RMSE модели {metrics['RMSE модели']:.5g}, среднего {metrics['RMSE среднего']:.5g} · "
                                 f"отрицательных прогнозов {metrics['Отрицательных прогнозов']}")
        else:
            self.verdict.setText(metrics["Проверка недоступна"])
        fill(self.predictions, self.forecasts)
        fill(self.coefficients, self.notes)
        fill(self.cases, self.complete)

    def trace(self, entry, column):
        keys = self.report.keys[self.cells.indexOfTopLevelItem(entry)]
        if keys:
            self.analysis.archive.open_cells(*keys[0])
            self.accept()
            self.analysis.accept()

    def export(self):
        name, _ = QFileDialog.getSaveFileName(self, "Расчёт ЮФУ", "Факторы.xlsx", "Excel (*.xlsx)")
        if not name:
            return
        path = Path(name)
        if path.suffix.lower() != ".xlsx":
            path = Path(name + ".xlsx")
        settings = [("Отклик Y", self.report.title)]
        settings.extend(("База · " + model.COLUMNS[i], v) for i, v in zip(factors.AXES, self.report.reference))
        settings.extend((f"X{i}", box.currentText()) for i, box in enumerate(self.predictors, 1))
        settings.extend([("Δ", "Среднее минус базовый вариант при том же годе и материале. "
                         "Δ, % = 100 × Δ / среднее базы, если оно не равно нулю."),
                         ("Взаимодействия", "Разности разностей относительно выбранных уровней. "
                          "Пусто при отсутствии сравнения. SD — выборочное стандартное отклонение записей."),
                         ("Совпадение", "Один шифр сосуда или делянки, год и вариант. "
                          "Число совместных пар может превышать число полных троек.")])
        model.export(path, self.analysis.data.digest, self.node, [
            ("Достаточность", ("Проверка", "Результат"), settings + self.report.checks),
            ("Сочетания", factors.HEADERS, self.report.groups),
            ("Совместные измерения", factors.COVERAGE, self.report.coverage),
            ("Модель", ("Параметр", "Значение"), self.notes),
            ("Полные записи", CASES, self.complete),
            ("Проверка модели", PREDICTIONS, self.forecasts)])
        self.summary.setText(f"Сохранено · {path}")
